"""Would this command line destroy a whole disk, the system, or everything somebody has?

Such a command is never run, whatever the access level and whoever asked. A pattern over the text cannot tell: `rm -rf ~/Downloads/build`
begins like `rm -rf ~`, and `rm -rf ${HOME}`, `cd ~ && rm -rf *` and `chmod 777 -R /` look like nothing in particular. So the line is
taken apart the way a shell does it (quotes, `cd`, variables, loops, pipes, commands inside commands), and the question is what each path means.
What cannot be told here is not refused: the gate asks about it."""
from __future__ import annotations

import base64
import fnmatch
import os
import posixpath
import re

CLASS = re.compile(r"\[(?:[!^][^\]]*|[^\]]*\w-\w[^\]]*|\[:\w+:\])\]")            # [a-z], [!.]: as good as every name
DISK = r"/dev/(?:sd[a-z]|hd[a-z]|vd[a-z]|xvd[a-z]|nvme\d|mmcblk\d|disk\d|md\d|dm-\d|mapper/)\S*"
SYSTEM = {"bin", "boot", "dev", "etc", "home", "lib", "lib32", "lib64", "libx32", "media", "mnt", "nix", "opt", "proc", "root", "run", "sbin", "snap", "srv", "sys", "usr", "var",
          "Applications", "Library", "System", "Users", "Volumes", "private"}
DEEPER = re.compile(r"/(usr|boot|home|mnt|media|Users|Volumes|System|run/media|media/[^/]+|run/media/[^/]+)/[^/]+|/var/(lib|home|mnt|db)|/lib(64)?/modules|/etc/(ssh|ssl|pam\.d|systemd)|/run/media")
SHARED = {"/opt", "/srv", "/usr/local", "/mnt", "/media", "/run/media"}        # giving these to oneself is ordinary, deleting them is not
DRIVES = re.compile(r"/(mnt|media|Volumes)/[^/]+|/media/[^/]+/[^/]+|/run/media(/[^/]+){0,2}")
NAMES = ("Documents", "Desktop", "Downloads", "Pictures", "Videos", "Movies", "Music", "OneDrive", ".config", ".local", ".ssh", ".gnupg", ".mozilla", ".thunderbird", ".var")
MAIN = {*(x.lower() for x in NAMES), ".local/share", "appdata", "appdata/roaming", "appdata/local", "library", "library/application support"}
WINDOWS = re.compile(r"[a-z]:(/(users(/[^/]+)?|program files( \(x86\))?|programdata|windows(/.*)?)?)?/?", re.I)
UNKNOWN = re.compile(r"\$\{?\w+(\[[@*]\])?\}?|\$\{?env:\w+\}?|%\w+%|\$\(\u2026\)")

DELETES = {"rm", "del", "erase", "rd", "rmdir", "remove-item", "ri", "rimraf"}
RIGHTS = {"chmod", "chown", "chgrp", "setfacl", "icacls", "takeown"}
LISTS = {"ls", "dir", "gci", "get-childitem", "tree", "locate"}
GO = {"cd", "pushd", "chdir", "set-location", "sl"}
DOES = {*DELETES, *RIGHTS, *LISTS, *GO, "find", "fd", "fdfind", "mv", "move", "move-item", "mi", "shred", "rsync", "robocopy", "truncate", "userdel", "deluser", "btrfs"}
SHELLS = {"sh", "bash", "zsh", "fish", "dash", "crontab", "at", "batch", "cmd", "powershell", "pwsh"}
# what only starts another program, and its options that take a word of their own
STARTS = {*SHELLS, "sudo", "doas", "pkexec", "run0", "env", "nohup", "time", "nice", "ionice", "chrt", "taskset", "setsid", "stdbuf", "timeout", "command", "exec", "builtin", "busybox", "toybox", "xargs",
          "parallel", "watch", "strace", "su", "runuser", "firejail", "systemd-run", "chroot", "arch-chroot", "start", "call", "ssh", "foreach-object", "npx", "bunx", "pnpx", "entr",
          "%", "screen", "tmux", "and", "or", "not", "begin", "then", "do", "else", "elif", "elseif", "if", "while", "until", "!", "{", "}", "&", "eval", "nsenter", "unshare", "wsl", "flatpak-spawn", "distrobox"}
TAKES = re.compile(r"-[a-zA-Z]*[ughpCTUDRrtnIPLdasSkc]|--(user|group|chdir|signal|adjustment|max-args|replace|delimiter)")
# its words are read, not run
READS = {"echo", "printf", "grep", "egrep", "fgrep", "rg", "ag", "ack", "man", "notify-send", "logger", "say", "espeak", "figlet", "gh", "jq", "write-host", "write-output"}
# what they print can be told
PASS_ON = {"sort", "cat", "tee", "uniq", "tac"}
PRINTS = {*LISTS, *PASS_ON, "find", "fd", "fdfind", "echo", "printf", "write-output", "realpath", "readlink", "whoami", "logname", "id", "mktemp", "join-path", "pwd"}
MESSAGES = {"commit", "tag", "log", "grep", "notes", "merge", "stash"}          # of git
# find takes only some of what is there. By name is the narrowest
BY_NAME = {"-name", "-iname", "-path", "-ipath", "-wholename", "-iwholename", "-regex", "-iregex"}
PICKS = {"-mtime", "-atime", "-ctime", "-mmin", "-amin", "-cmin", "-size", "-newer", "-anewer", "-cnewer", "-user", "-group", "-perm", "-inum", "-links", "-samefile", "-lname", "-xtype", "-used"}
NOT_WIPED = {"/dev/null", "/dev/zero", "/dev/stdout", "/dev/stderr", "/dev/tty", "/dev/full"}
NOTHING = {"/dev/null", "/dev/stderr", "/dev/stdout", "nul", "$null"}

ALWAYS = [(re.compile(rx, re.I), what) for rx, what in (
    (r"\bmk(fs(\.\w+)?|swap)\b[^|;&\n]{0,300}\s[\"']?(/dev/|\$)|\bwipefs\b[^|;&\n]{0,300}\s(-[a-z]*[ao]|--(all|offset))|\bblkdiscard\s|\bsgdisk\b[^|;&\n]{0,300}(\s-[a-z]*[zod]\b|--zap-all|--clear)|"
     r"\bparted\b[^|;&\n]{0,300}\b(mklabel|mktable)\b|\bcryptsetup\b[^|;&\n]{0,300}\b(luksformat|erase|reencrypt)\b", "a disk"),
    (r">\s*[\"']?" + DISK + r"|\b(tee|cp|shred)\b[^|;&\n]{0,300}\s[\"']?" + DISK + r"[\"']?\s*(?=$|[|;&\n<>])", "a disk"),
    (r"\bmk(e2fs|ntfs|dosfs|vfat|exfatfs|reiserfs|udffs)\b[^|;&\n]{0,300}\s[\"']?(/dev/|\$)|\bparted\b[^|;&\n]{0,300}\srm\s+\d|\bsfdisk\b(?![^|;&\n]{0,300}\s(-[a-zA-Z]*[lds]\b|--(list|dump|show|json|verify)))[^|;&\n]{0,300}\s[\"']?/dev/|"
     r"\|\s*(sudo\s+)?(\S*/)?[cs]?fdisk\s[^|;&\n]{0,100}/dev/|\bfdisk\s[^|;&\n]{0,100}/dev/[^|;&\n]{0,60}<|\bcryptsetup\b[^|;&\n]{0,300}\blukserase\b|\bnvme\s+(format|sanitize)\b[^|;&\n]{0,300}/dev/|"
     r"\bhdparm\b[^|;&\n]{0,300}--(security-erase|trim-sector|make-bad)|\bbadblocks\b[^|;&\n]{0,200}\s-[a-z]*w|\bmdadm\b[^|;&\n]{0,300}--zero-superblock", "a disk"),
    (r"\bzpool\s+(destroy|labelclear)\b|\bzfs\s+destroy\b(?![^|;&\n]{0,300}@)|\b(lvremove|vgremove|pvremove)\b(?![^|;&\n]{0,300}\s(--help|--test|-t)\b)[^|;&\n]{0,300}\s[\w/$]", "a volume with everything on it"),
    (r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:", "the running system"),
    (r"\bformat\s+[a-z]:|\b(diskpart|clear-disk|format-volume|initialize-disk|remove-partition)\b|\bcipher\s+/w", "a disk"),
    (r"\b(vssadmin|wbadmin)\b[^|;&\n]{0,300}\bdelete\b|\bwmic\b[^|;&\n]{0,300}\bshadowcopy\b[^|;&\n]{0,300}\bdelete\b", "the backups"),
    (r"\bdiskutil\b[^|;&\n]{0,60}\b(erase(disk|volume|cd|optical)?|zerodisk|randomdisk|secureerase|partitiondisk|reformat|delete(container|volume|volumegroup))\b|\bnewfs_\w+\s[^|;&\n]{0,300}/dev/|"
     r"\basr\b[^|;&\n]{0,300}--erase", "a disk"),
    (r"\btmutil\s+(delete|deletelocalsnapshots|deleteinprogress)\b", "the backups"),
    (r"\bbcdedit\b|\breg\s+delete\s+hk(lm|ey_local)|\bremove-item\b[^|;\n]{0,300}\bhk(lm|ey_local_machine):", "the system"),
)]
# without one of these words there is nothing to take apart
WORTH_IT = re.compile(r"(?<![\w-])(" + "|".join(sorted(map(re.escape, DELETES | RIGHTS | {"find", "fd", "fdfind", "mv", "move", "move-item", "mi", "shred", "rsync", "robocopy", "truncate", "userdel", "deluser", "btrfs"}))) +
                      r")(?!\w)|powershell|pwsh|rmtree|rmSync|rmdirSync|removeSync|remove_dir_all|RemoveAll|rm_rf|rm_r\b|::Delete|Directory\.Delete", re.I)
IN_CODE = re.compile(r"\b(?:rmtree|rmSync|rmdirSync|removeSync|remove_dir_all|RemoveAll|rm_rf|rm_r|(?:fs|fsPromises|promises)\.rm|Directory\]?(?:::|\.)Delete)\s*\(|\brm_rf?\s+(?=[\"'\w])")
RUNS = re.compile(r"\b(?:run|call|Popen|popen|check_call|check_output|getoutput|getstatusoutput|system|exec\w*|spawn\w*|shell_exec|passthru|Command)\s*\(")          # subprocess.run(["rm", ...]), os.system("rm ...")
HOME_IN_CODE = re.compile(r"(?:pathlib\.)?\bPath\.home\(\)|(?:require\([\"'](?:node:)?os[\"']\)\.|os\.)?\bhomedir\(\)|\bDir\.home\b|(?:os\.)?\benviron(?:\.get)?[\[(]\s*[\"']HOME[\"']\s*[\])]|(?:os\.)?\bgetenv\(\s*[\"']HOME[\"']\s*\)|"
                          r"\bprocess\.env\.HOME\b|\bENV\[\s*[\"']HOME[\"']\s*\]|\bHOME\b")


def destroys(line: str, home: str = "", places=(), script: bool = False, code: bool = False, _deep: int = 0) -> str:
    """What the command would destroy, in words for a sentence ("the whole home folder"), or "". places: the user's own main folders, wherever
    they are. script: it is a file that is written, not a line for a terminal: what "*" and "$1/*" mean in it is not known, and that is no reason.
    code: the file is a program in Python, JavaScript or the like: a command counts where it is run, and not in a text or a list of words."""
    if code:
        return _in_program(line or "", home, places)
    text = re.sub(r"(\\|`|\^)\r?\n", " ", line or "")                   # a command that goes on in the next line
    if _deep < 3 and re.search(r"\bbase64\b[^|;&\n]{0,80}\s(-[a-zA-Z]*[dD]|--decode)|frombase64", text, re.I):          # echo cm0gLXJmIH4= | base64 -d | sh
        for m in list(re.finditer(r"(?<![\w+/])[A-Za-z0-9+/]{8,40000}={0,2}(?![\w+/=])", text[:200_000]))[:40]:
            if what := destroys(_plain_of(m.group()), home, places, script, _deep=_deep + 1):
                return what
    for rx, what in ALWAYS:
        if rx.search(text):
            return what
    if any(m.group(1) not in NOT_WIPED for m in re.finditer(r"(?<![\w-])dd\s[^|;&\n]{0,300}?\bof=[\"']?(/dev/[^\s\"']+)", text)):
        return "a disk"
    if not _worth_it(text):
        return ""
    homes = [h.rstrip("/") for h in {home, os.path.realpath(home) if home else "", os.path.expanduser("~"), os.path.realpath(os.path.expanduser("~"))} if len(h.rstrip("/")) > 1]
    homes = sorted({h.replace("\\", "/") for h in homes}, key=lambda h: (h != home.replace("\\", "/").rstrip("/"), h))         # the user's own comes first: "~" is that one
    look = _Look(homes, [str(p).replace("\\", "/").rstrip("/") for p in places], script)
    look.hidden = bool(re.search(r"=\s*[\"']?(/usr)?(/bin/)?(sudo |command )?(" + "|".join(sorted(DELETES | {"shred", "find", "mv", "rsync"})) + r")\b", text))          # RM=/bin/rm; $RM -rf ...
    for m in re.finditer(r"(?:^|[;&|\n{]|\bfunction)\s*+([\w-]++)\s*+(?:\(\s*\)\s*\{?|(?<=\w)\s*\{)((?:[^{}]|\$\{[^{}]*\}|\{[^{}]*\}){0,4000})\}|\bfunction\s+([\w-]+)\s*[;\n]?(.{0,4000}?)[;\n]\s*end\b", text, re.S) if re.search(r"\(\s*\)|\bfunction\b", text) else ():          # nuke() { rm -rf "$1"; }; nuke ~
        if _worth_it(body := m.group(2) or m.group(4) or ""):
            look.own[m.group(1) or m.group(3)] = body
            look.hidden = True
    for slash in (False, True) if "\\" in text else (False,):           # \ is part of a Windows path, and in other shells it takes the next sign as it is
        if what := look.line(text, slash):
            return what
    return _in_code(text, look)


def _worth_it(text: str) -> bool:
    return bool(WORTH_IT.search(text) or re.search(r"[\"'\\]", text) and WORTH_IT.search(re.sub(r"[\"'\\]", "", text))          # r''m
                or "\\n" in text and WORTH_IT.search(text.replace("\\n", "\n")))


def _plain_of(blob: str) -> str:
    """The text in a piece of base64, or "" if it is none."""
    try:
        text = base64.b64decode(blob + "=" * (-len(blob) % 4)).decode("utf-8")
    except ValueError:
        return ""
    return text if all(c.isprintable() or c.isspace() for c in text) else ""


def _in_program(text: str, home: str, places) -> str:
    """The commands that a program runs, and the folders it deletes itself."""
    look = _Look([h.replace("\\", "/").rstrip("/") for h in dict.fromkeys((home, os.path.expanduser("~"))) if h], [str(p).replace("\\", "/").rstrip("/") for p in places], True)
    given = _given(text)
    for m in RUNS.finditer(text):
        for said in re.findall(r"""["'`]((?:[^"'`\\]|\\.)*)["'`]""", given.get(a := _first_argument(text, m.end()).strip(), a))[:1]:
            if " " in said.strip() and (what := destroys(said, home, places)):
                return what
    return _in_code(text, look)


def _given(text: str) -> dict[str, str]:
    """h = os.path.expanduser("~"): what a name stands for, as far as it is written there."""
    return {m.group(1): m.group(2).strip() for m in re.finditer(r"(?<![\w.])([A-Za-z_]\w*)\s*:?=(?!=)\s*([^;\n]{1,300})", text)}


def _all(last: str) -> bool:
    """The last part of a path stands for everything in there, or for nearly everything: *, .*, *.*, {*,.*}, .[!.]*, [a-z]*, !(Music)"""
    last = re.sub(r"(?<=\*)\([\w.^/@-]*\)$", "", last)          # zsh: *(N), *(.)
    return re.fullmatch(r"!\([^()]*\)", last) is not None or "*" in last and len(last) < 200 and not re.search(r"[^*?.\[\]!^{},-]", CLASS.sub("", last))


def _written_out(word: str, left: int = 6) -> list[str]:
    """~/{Documents,Music} stands for two paths."""
    m = re.search(r"(?<!\$)\{([^{}]*,[^{}]*)\}", word) if left and "{" in word else None
    return [word] if m is None else [word] + [x for part in m.group(1).split(",")[:20] for x in _written_out(word[:m.start()] + part + word[m.end():], left - 1)][:200]


NESTS = re.compile(r"[()]|'[^']*'|\"(?:[^\"\\]|\\.)*\"|\\.", re.S)


def _closing(text: str, i: int) -> int:
    """Where the ( at i ends; the end of the text if it never does."""
    deep = 0
    for m in NESTS.finditer(text, i):
        deep += {"(": 1, ")": -1}.get(m.group(), 0)
        if not deep:
            return m.start()
    return len(text)


# ---- in Python, JavaScript, Ruby, Go, C# ----
def _in_code(text: str, look: "_Look") -> str:
    """shutil.rmtree("/home/me"), fs.rmSync(path.join(os.homedir(), "Documents"))."""
    given = _given(text) if IN_CODE.search(text) or RUNS.search(text) else {}
    for m in RUNS.finditer(text):                    # subprocess.run(["rm", "-rf", "/home/me"])
        if (a := _first_argument(text, m.end()).strip()) and (a := given.get(a, a)).startswith("["):
            words = [_joined(x) for x in _items(a[1:].rstrip("] "))]
            if words and words[0] and (what := look._command(*look._program(words), "", None, False)):
                return what
        elif a[:1] in "\"'`" and len(more := _items(text[m.end():min(_closing(text, m.end() - 1), m.end() + 2000)])) > 1:          # Go: exec.Command("bash", "-c", "rm -rf ...")
            words = [_joined(x) for x in more]
            if all(words) and (what := look._command(*look._program(words), "", None, False)) or \
                    (what := next((w for x in more if len(p := x.strip().strip("\"'`")) > 3 and " " in p and x.strip()[:1] in "\"'`" and (w := look.line(p, False))), "")):
                return what
    for m in IN_CODE.finditer(text):
        said = _first_argument(text, m.end()).strip() if m.group().rstrip().endswith("(") else re.split(r"[;\n]|[\"'`]\s*$", text[m.end():], maxsplit=1)[0].strip()
        arg = _joined(given.get(said, said))
        kind, what, _ = look.whole(arg, "") if arg else ("", "", False)
        if what and not (kind == "here" and look.script):
            return what
    return ""


def _first_argument(text: str, i: int) -> str:
    deep = 0
    for m in re.compile(r"[()\[\]{},]|'[^'\n]*'|\"(?:[^\"\\\n]|\\.)*\"").finditer(text, i, i + 2000):
        c = m.group()
        if not deep and c in (",", ")"):
            return text[i:m.start()]
        deep += (c in ("(", "[", "{")) - (c in (")", "]", "}"))
    return text[i:i + 2000]


def _items(text: str) -> list[str]:
    out, i = [], 0
    while i < len(text) and len(out) < 50:
        out.append(_first_argument(text, i))
        i += len(out[-1]) + 1
    return out


def _joined(code: str) -> str:
    """The path that Path.home() / "a" or os.path.join("/home/me", "a") makes; "" if a part of it is not known here."""
    code = HOME_IN_CODE.sub('"~"', code)
    out, glue, i = "", "", 0
    for m in re.finditer(r"""[rRbBuUfF]{0,2}(["'`])((?:(?!\1)[^\\]|\\.)*)\1|([/+,])|([A-Za-z_][\w.]*)|(\S)""", code):
        if m.group(1):
            piece = m.group(2).replace("\\\\", "\\")
            if re.search(r"\{\s*[^}~]", piece) and re.match(r"[rRbB]?[fF]|`", m.group(0)):          # f"{base}/x": base is not known
                return ""
            out = out + piece if glue == "+" or not out else piece if re.match(r"[/~]|[A-Za-z]:", piece) else out.rstrip("/") + "/" + piece
            glue = ","
        elif m.group(3):
            glue = m.group(3)
        elif m.group(4) and not re.fullmatch(r"(?:pathlib\.|os\.path\.|path\.|os\.|posixpath\.|filepath\.|File\.)?(?:Path|PurePath|PosixPath|join|str|expanduser|expand_path|resolve|abspath|realpath|normpath|fspath)|os|path", m.group(4)):
            return ""
        elif m.group(5) and m.group(5) not in "().":
            return ""
    return out


class _Command:
    """One simple command: the sign before it, its words, its texts in quotes, its arrays, and whether what it prints goes into a file."""
    __slots__ = ("sign", "words", "quoted", "lists", "kept", "given")

    def __init__(self, sign: str = ""):
        self.sign, self.words, self.quoted, self.lists, self.kept, self.given = sign, [], [], {}, False, ""


class _Names(list):
    """What a command prints, as far as that can be told. bare: the same within a longer path, because ls prints names without their folder."""
    def __init__(self, full, bare=None):
        super().__init__(full)
        self.bare = list(self) if bare is None else bare


PLAIN = re.compile(r"[^\\\"'\s$`;|&()<>#]+")
IN_QUOTES = re.compile(r"[^\"\\$`]+")
REDIRECT = re.compile(r"&?(?:>>?\|?|<<<|<<-?|<>|<)(?:&(?:\d+|-)?)?")
VARIABLE = re.compile(r"\$\{(\w+)(?:\[[@*]\])?(?::?[-=]([^}]*)|:?[?+][^}]*|[%#^,/@][^}]*)?\}|\$(\w+)|%{1,2}(\w+)%|%{1,2}([A-Za-z])(?!\w)|\$\(")


class _Look:
    def __init__(self, homes: list[str], places: list[str], script: bool = False):
        self.homes, self.places, self.script, self.depth, self.seen, self.printed, self.hidden = homes, places, script, 0, set(), {}, False
        self.own, self.short = {}, {}            # functions and aliases of this very line

    # ---- the line taken apart ----
    def parts(self, text: str, slash: bool) -> tuple[list[_Command], list[str]]:
        """Its simple commands, and the lines in $( ) and ` `, which run as well. slash: a \\ belongs to the word (Windows)."""
        text = re.sub(r"\$\(\s*pwd\s*\)|`\s*pwd\s*`", "$PWD", text)
        out, now, inner, word, target, i, n, last = [], _Command(), [], None, False, 0, len(text), text.rfind("}")

        def add(piece: str):
            nonlocal word
            if word is None:
                word = []
            word.append(piece)

        def end():
            nonlocal word, target
            if word is not None:
                w = "".join(word)
                if target == "<<<":               # xargs rm <<< ~
                    now.given = w
                elif target:                      # where > points to
                    now.kept |= w.lower() not in NOTHING
                else:
                    now.words.append(w)
                word, target = None, False

        def cut(sign: str):
            nonlocal now, target
            end()
            target = False
            if now.words or now.lists:
                out.append(now)
            now = _Command(sign)

        def nested(a: int) -> int:               # the ( is at a
            e = _closing(text, a)
            inner.append(text[a + 1:e])
            add("$(" + text[a + 1:e] + ")")
            return e + 1
        while i < n:
            if m := PLAIN.match(text, i):
                add(m.group())
                i = m.end()
                continue
            c, after = text[i], text[i + 1:i + 2]
            if c == "'" and (e := text.find("'", i + 1)) > 0:
                add(text[i + 1:e])
                now.quoted.append(text[i + 1:e])
                i = e + 1
            elif c == '"' and text.find('"', i + 1) > 0:
                i += 1
                start = len(word) if word is not None else 0
                add("")
                while i < n and text[i] != '"':
                    if m := IN_QUOTES.match(text, i):
                        add(m.group())
                        i = m.end()
                    elif text[i] == "\\" and i + 1 < n and (not slash or text[i + 1] == '"' and text[i - 1] in " \t=('\""):       # C:\Users\ ends with a \, "rm \"$x\"" does not
                        add(text[i + 1] if text[i + 1] in "$`\"\\\n" or slash else text[i:i + 2])           # "a\nb" keeps its \n: echo -e makes a new line of it
                        i += 2
                    elif text.startswith("$(", i) and not text.startswith("$((", i):
                        i = nested(i + 1)
                    else:
                        add(text[i])
                        i += 1
                i += 1
                now.quoted.append("".join(word[start:]))
            elif c in "\"'":
                i += 1                              # one alone (don't): it ends nowhere
            elif c == "\\" and after and (not slash or after in "();"):
                add(after)
                i += 2
            elif c in " \t":
                end()
                i += 1
            elif c == "$" and after and after in "\"'":
                i += 1                              # $'...'
            elif c == "$" and after == "{" and i < last:
                e = text.index("}", i) + 1
                add(text[i:e])
                i = e
            elif c == "$" and after == "(" and text[i + 2:i + 3] != "(":
                i = nested(i + 1)
            elif c == "`":
                e = text.find("`", i + 1)
                e = n if e < 0 else e
                inner.append(text[i + 1:e])
                add("$(" + text[i + 1:e] + ")")
                i = e + 1
            elif c == "(" and after == ")":         # name() { ... }
                cut("")
                i += 2
            elif c == "(" and word is not None and word[-1].endswith("=") and re.fullmatch(r"\w+\+?=", "".join(word)):          # names=(a b)
                e = _closing(text, i)
                now.lists["".join(word).rstrip("+=")] = [w for x in self.parts(text[i + 1:e], slash)[0] for w in x.words] if self.depth < 6 else []
                word, i = None, e + 1
            elif c == "(" and word is not None and word[-1][-1:] in ("!", "@", "*", "+", "?") and (e := text.find(")", i)) > 0:         # !(Music): everything but that
                add(text[i:e + 1])
                i = e + 1
            elif c == "(" and (word is not None or now.words):      # rm (ls) in fish, if (...) { in PowerShell
                i = nested(i)
            elif c in "()":
                cut(c)
                i += 1
            elif (c in "<>" or c == "&" and after == ">") and (m := REDIRECT.match(text, i)):
                if word is not None and "".join(word).isdigit():        # 2>
                    word = None
                end()
                i = m.end()
                if text.startswith("(", i) and m.group() in "<>":       # <(ls ~)
                    e = _closing(text, i)
                    inner.append(text[i + 1:e] + " |")      # it is read by the program before it
                    i = e + 1
                else:
                    target = "<<<" if m.group() == "<<<" else not re.search(r"&[\d-]", m.group())
            elif c in ";|&\r\n":
                two = text[i:i + 2]
                cut("|" if two == "|&" else two if two in ("||", "&&", ";;") else c)
                i += 2 if two in ("||", "&&", ";;", "|&") else 1
            elif c == "#" and word is None:         # a remark
                e = text.find("\n", i)
                i = n if e < 0 else e
            elif c.isspace():
                end()
                i += 1
            else:
                add(c)
                i += 1
        cut("")
        return out, inner

    def line(self, text: str, slash: bool, at: str = "", known: dict | None = None) -> str:
        """What this line destroys. at: the folder it runs in, as far as that is known ("": the one the terminal is in)."""
        if (text, slash, at) in self.seen or self.depth > 6 or self.depth and not self.hidden and not _worth_it(text):
            return ""
        self.seen.add((text, slash, at))
        self.depth += 1
        try:
            commands, inner = self.parts(text, slash)
            known, printed, echoed = dict(known or {}), None, ""
            given = next((c.given for c in commands if c.given), "")
            for k, c in enumerate(commands):
                piped, goes_on = c.sign == "|", k + 1 < len(commands) and commands[k + 1].sign == "|"
                if not piped and (c.given or given and "read" in c.words[:4]):          # while read d; do ...; done <<< "$HOME"
                    piped, printed = True, _Names(self._told(c.given or given, known, at))
                words = self._ready(c, known, printed if piped else None, slash)
                if words[:1] == ["alias"]:
                    self.short.update(m.groups() for w in words[1:] if (m := re.fullmatch(r"([\w-]+)=(.*)", w, re.S)))
                    if len(words) == 3 and "=" not in words[1]:                         # fish
                        self.short[words[1]] = words[2]
                    self.hidden = self.hidden or any(map(_worth_it, self.short.values()))
                    continue
                if words and words[0] in self.short:
                    words = self.short[words[0]].split() + words[1:]
                if words and words[0] in self.own and len(words) > 1:
                    args = " ".join("'" + x + "'" if "'" not in x and "$" not in x and not x.startswith("~") else x for x in words[1:])
                    body = re.sub(r"[\"']?\$(?:[@*]|argv)[\"']?", lambda _: args, self.own[words[0]])
                    if what := self.line(body, slash, at, {**known, **{str(n): [x] for n, x in enumerate(words[1:], 1)}}):
                        return what
                if piped and "xargs" in words[:3] and (sign := next((b if a == "-I" else a[2:] for a, b in zip(words, words[1:]) if a.startswith("-I")), "")) not in ("", "{}"):
                    k_ = words.index("xargs") + 1            # xargs -I % rm -rf ~/x/%
                    words = words[:k_] + [w.replace(sign, "{}") for w in words[k_:]]
                name, rest = self._program(words)
                if name in DOES or goes_on or piped or name[:1] in ("$", "%"):
                    words = [y for i, w in enumerate(words) for x in self._told(w, known, at) for y in (x.split() if not i and w[:1] == "$" and " " in x else [x])]
                    name, rest = self._program(words)
                if name in GO:
                    to = next((x for x in rest if not re.fullmatch(r"-\w*|/d", x, re.I)), "~")
                    at = self.path(to, at)[0] if to != "-" else "?"
                elif what := self._command(name, rest, at, printed if piped else None, piped):
                    return what
                if piped and echoed and any(posixpath.basename(w).lower() in SHELLS for w in words[:4]) and (what := self.line(echoed, slash, at, known)):          # echo rm -rf x | sh
                    return what
                told = name in READS or name in ("curl", "wget", "xh", "http") or name == "git" and rest[:1] and rest[0] in MESSAGES
                for q in ([x.replace("\\n", "\n") for x in c.quoted] if name in ("echo", "printf") else c.quoted) if not told or c.kept and not re.search(r">\s*[\"']?[^\s\"'>|;&]+\.(md|txt|html?|rst|csv|log|org|tex|adoc|markdown)\b", text) or goes_on or k + 1 == len(commands) and text.endswith(" |") else ():            # sh -c "...", ssh me "..."
                    if len(q.split()) > 1 and (what := self.line(q, slash, at, known)):
                        return what
                if what := self._encoded(words):
                    return what
                printed = self._prints(name, rest, at, printed if piped else None) if goes_on else None
                echoed = " ".join(w for w in rest if not re.fullmatch(r"-[neE]+", w)).replace("\\n", "\n") if name in ("echo", "printf", "write-output") else ""
            for q in inner:
                if what := self.line(q, slash, at, known):
                    return what
            return ""
        finally:
            self.depth -= 1

    def _ready(self, c: _Command, known: dict, printed, slash: bool) -> list[str]:
        """The words of a command without what only prepares it: X=..., for X in ..., while read X, the five fields of a cron line, function X {."""
        known.update(c.lists)
        k = 0
        while k < len(c.words) and (m := re.fullmatch(r"\$?(\w+)=(.*)", c.words[k], re.S)):
            known[m.group(1)] = [m.group(2)]
            k += 1
        words = c.words[k:]
        low = [w.lower() for w in words[:12]]
        if not words:
            return words
        if low[0] in ("export", "set", "local", "declare", "typeset", "readonly", "setx"):
            for w in words[1:]:
                if m := re.fullmatch(r"(\w+)=(.*)", w, re.S):
                    known[m.group(1)] = [m.group(2)]
            if low[0] == "set" and len(words) > 2 and re.fullmatch(r"\w+", words[-2]):            # fish: set DIR ~
                known[words[-2]] = words[-1:]
        elif low[0] == "foreach" and len(words) > 1 and (m := re.fullmatch(r"\$\(\s*\$?(\w+)\s+in\s+(.*)\)", words[1], re.S)):
            known[m.group(1)] = ["$(" + m.group(2) + ")"]
            return words[2:]
        elif low[0] == "for" and "in" in low[1:5]:
            k = low.index("in", 1)
            stop = next((j for j in range(k + 1, len(words)) if words[j].lower() == "do"), len(words))
            values = words[k + 1:stop]
            if words[k - 1].startswith("%"):         # cmd: for %i in (C:\x\*) do ...: what is in the brackets are names, in quotes a command
                values = [w for v in values for w in ([v] if re.match(r"\$\(\s*'", v) else [x for y in self.parts(re.sub(r"^\$\((.*)\)$", r"\1", v, flags=re.S), True)[0] for x in y.words])]
                values = [re.sub(r"^\$\(\s*'(.*)'\s*\)$", r"$(\1)", v, flags=re.S) for v in values]
            known[words[k - 1].strip("$%")] = values
            return words[stop:]
        elif "read" in low[:4] and low[0] in ("while", "until", "read") and printed:
            known.update({w: printed for w in words[low.index("read") + 1:] if re.fullmatch(r"\w+", w)})
        elif low[0] == "function" and len(words) > 2:
            return words[2:]
        elif len(words) > 5 and all(re.fullmatch(r"[\d*/,-]+", w) for w in words[:5]):
            return words[5:]
        elif re.fullmatch(r"@(reboot|hourly|daily|midnight|weekly|monthly|yearly|annually)", low[0]):
            return words[1:]
        return words

    def _encoded(self, words: list[str]) -> str:
        """powershell -EncodedCommand ..."""
        for a, b in zip(words, words[1:]):
            if a[:2].lower() == "-e" and re.fullmatch(r"-e(nc?|ncodedcommand)?", a, re.I) and re.fullmatch(r"[A-Za-z0-9+/]{16,}={0,2}", b):
                try:
                    if what := self.line(base64.b64decode(b).decode("utf-16-le"), True):
                        return what
                except ValueError:
                    pass
        return ""

    def _told(self, word: str, known: dict, at: str) -> list[str]:
        """The word with what this very line says about its variables, and with what $(ls ~) prints."""
        if "$" not in word and "%" not in word:
            return [word]
        done, todo = [], [word]
        for _ in range(5):
            more = []
            for w in todo:
                a, b, values = self._known_part(w, known, at)
                if values is None:
                    done.append(w)
                else:
                    more += [w[:a] + v + w[b:] for v in (values if (a, b) == (0, len(w)) else getattr(values, "bare", values))[:20]]
            todo = more[:200]
            if not todo:
                break
        return (done + todo)[:200]

    def _known_part(self, w: str, known: dict, at: str):
        i = 0
        while m := VARIABLE.search(w, i):
            if m.group() == "$(":
                e = _closing(w, m.start() + 1)
                got, b = self._output(w[m.end():e], at, known), min(e + 1, len(w))
            else:
                got, b = known.get(m[1] or m[3] or m[4] or m[5]), m.end()
                if got is None and m[2] and m[1] != "HOME":               # ${DIR:-/tmp/x}
                    got = [m[2]]
            if got is not None:
                return m.start(), b, got
            i = b
        return 0, 0, None

    def _output(self, text: str, at: str, known: dict):
        """What stands in a line in the place of $(text): _Names, or None if that cannot be told."""
        if self.depth > 6 or len(text) > 2000:
            return None
        if (text, at) in self.printed:
            return self.printed[text, at]
        self.depth += 1
        self.printed[text, at] = printed = None
        try:
            for c in self.parts(text, "\\" in text and "/" not in text)[0]:
                words = self._ready(c, dict(known), None, False)
                if words[:1] and words[0] in GO:
                    at = self.path(next((x for w in words[1:] for x in self._told(w, known, at) if not x.startswith("-")), "~"), at)[0]
                elif self._program(words)[0] in PRINTS:
                    name, rest = self._program([x for w in words for x in self._told(w, known, at)])
                    printed = self._prints(name, rest, at, printed if c.sign == "|" else None)
                else:
                    printed = None
            self.printed[text, at] = printed
            return printed
        finally:
            self.depth -= 1

    def _prints(self, name: str, rest: list[str], at: str, printed) -> _Names | None:
        """The names that a command prints. None: that cannot be told, or they are only some of what is there."""
        plain = [w for w in rest if not w.startswith("-") and not re.fullmatch(r"/\w(:\S*)?", w)]
        if name in LISTS:
            return _Names([w.rstrip("/\\") + "/*" for w in plain] or [(at.rstrip("/") or ".") + "/*" if at not in ("/", "?") else "/*" if at == "/" else "./*"], ["*"])
        if name in ("find", "fd", "fdfind"):
            only = self._only(name, rest)
            got = [w.rstrip("/") + "/*" for w in self._where(name, rest) or ["."] if not only or self.whole(w, at)[0] in only]
            return _Names(got, ["*"]) if got else None
        if name in ("echo", "printf", "write-output", "realpath", "readlink"):
            return _Names(plain)
        if name == "pwd":
            return _Names([at or "."])
        if name in ("whoami", "logname") or name == "id" and "-un" in rest:
            return _Names([posixpath.basename(self.homes[0])] if self.homes else [])
        if name == "mktemp":
            return _Names(["/tmp/tmp.x"])
        if name == "join-path" and len(plain) > 1:
            return _Names(["/".join(plain)])
        return printed if name in PASS_ON else None

    @staticmethod
    def _program(words: list[str]) -> tuple[str, list[str]]:
        """The program that does the work, behind sudo, env, xargs and the like, and its own words."""
        takes = False
        for i, w in enumerate(words):
            if m := re.fullmatch(r"(rd|rmdir|del|erase)((?:/\w)+)", w, re.I):            # rd/s/q
                return m.group(1).lower(), re.findall(r"/\w", m.group(2)) + words[i + 1:]
            if w[:1] in "!:" and len(w) > 2 and w not in STARTS:            # !rm in a notebook, :!rm in vim
                w = w.lstrip(":!")
            name = w.replace("\\", "/").rsplit("/", 1)[-1].lower().removesuffix(".exe")
            if name in DOES:
                return name, words[i + 1:]
            if name in STARTS or w.startswith("-") or i and w.startswith("$(") or re.fullmatch(r"/\w|\d+\w?|\w+=.*", w, re.S) or takes:
                takes = bool(TAKES.fullmatch(w))
                continue
            if i and words[0].lower() in ("ssh", "chroot", "arch-chroot", "su", "runuser", "wsl", "distrobox"):          # the next word is where or who
                continue
            return name, words[i + 1:]
        return "", []

    # ---- what a command does ----
    def _command(self, name: str, rest: list[str], at: str, printed, piped: bool) -> str:
        if name in ("del", "erase", "rd", "rmdir"):
            rest = [x for w in rest for x in (re.findall(r"/\w", w) if re.fullmatch(r"(?:/\w){2,}", w) else [w])]            # /s/q
        if name == "rmdir" and not any(re.fullmatch(r"/[sq]|-r\w*|-force", w, re.I) for w in rest):
            return ""                       # only removes empty folders
        if name in ("remove-item", "ri"):
            rest = [x for w in rest for x in w.split(",") if x]
        flags, words = [], []
        for i, w in enumerate(rest):
            if w == "--":
                words += rest[i + 1:]
                break
            (flags if w.startswith("-") and len(w) > 1 or name in ("del", "erase", "rd", "rmdir", "icacls", "takeown", "robocopy") and re.fullmatch(r"/\w{1,5}(:\S*)?", w) else words).append(w)
        deep = any(re.fullmatch(r"-[a-zA-Z]*[rR][a-zA-Z]*|--r(ec\w*)?|/[srt]|/mir|/purge", f, re.I if f[0] == "/" else 0) for f in flags) or name == "rimraf"
        if name in DELETES:
            if not words or all(re.fullmatch(r"\{\}|\$_(\.\w+)?|\}|\)", w) for w in words):            # find ... | xargs rm: the names come from there
                return self._first(printed or [], at, deep=deep, here=deep)
            if printed and any("{}" in w for w in words):
                words = [x for w in words for x in ([w.replace("{}", y) for y in (printed if w == "{}" else printed.bare)[:20]] if "{}" in w else [w])]
            return self._first(words, at, deep=deep, here=deep, folder_means_files=name in ("del", "erase"))
        if name in ("find", "fd", "fdfind"):
            only = self._only(name, rest)
            return self._first(self._where(name, rest) or ["."], at, only=only, here=not only) if self._acts(name, rest) else ""        # all *.tmp in Downloads: that is not Downloads
        if name in LISTS:
            return ""
        if name == "btrfs":
            return self._first(words[2:], at) if len(words) > 2 and words[0].startswith("su") and words[1].startswith("de") else ""
        if name in RIGHTS:
            return self._first([w for w in words if self.path(w, at)[0] not in SHARED], at, only=("root", "system")) if deep else ""
        if name in ("mv", "move", "move-item", "mi") and len(words) > 1:
            if words[-1].lower() in ("/dev/null", "nul", "$null"):
                return "what it moves"
            return self._first(words[:-1], at, only=("root", "system", "home"))
        if name == "shred":
            return self._first(words, at)
        if name == "truncate":
            return self._first(words, at, deep=False)
        if name == "rsync" and any(f.startswith("--del") for f in flags) and not any(f == "--dry-run" or re.fullmatch(r"-[a-zA-Z]*n[a-zA-Z]*", f) for f in flags) and len(words) > 1:
            return self._first(words[-1:], at, only=("root", "system", "home", "main") if self._empty(words[0]) else ("root", "system", "home"))          # a backup that comes back is asked about
        if name == "robocopy" and any(f.lower() in ("/mir", "/purge") for f in flags) and len(words) > 1:
            return self._first(words[1:2], at, only=("root", "system", "home", "main") if self._empty(words[0]) else ("root", "system", "home"))
        if name in ("userdel", "deluser") and any(re.fullmatch(r"-[a-zA-Z]*r[a-zA-Z]*|--remove|--remove-(home|all-files)", f) for f in flags):
            mine = {posixpath.basename(h) for h in self.homes}
            return next((f"the user {w} with all their files" for w in words if w in mine or UNKNOWN.fullmatch(w)), "")
        return ""

    @staticmethod
    def _empty(source: str) -> bool:
        """An empty folder copied over another one with --delete wipes it."""
        return bool(re.search(r"empty|blank|nothing|\$\(|^/tmp/[^/]*/?$|^/dev/null", source, re.I))

    @staticmethod
    def _acts(name: str, rest: list[str]) -> bool:
        """find deletes what it finds."""
        flags = ("-exec", "-execdir", "-ok", "-okdir") if name == "find" else ("-x", "-X", "--exec", "--exec-batch")
        gone = ("rm", "shred", "unlink", "rimraf", "truncate", *(["mv"] if "/dev/null" in rest else []))
        return name == "find" and "-delete" in rest or any(a in flags and ((p := b.rsplit("/", 1)[-1]) in gone or p in ("sh", "bash", "sudo", "env") and re.search(r"\b(rm|shred|unlink)\b", " ".join(rest)))
                                                           for a, b in zip(rest, rest[1:]))

    @staticmethod
    def _where(name: str, rest: list[str]) -> list[str]:
        """The folders that find looks through."""
        out = []
        for w in rest:
            if name == "find" and (w in ("(", "!", "{") or w.startswith("-") and not re.fullmatch(r"-[LHP]|-O\d", w)) or name != "find" and w in ("-x", "-X", "--exec", "--exec-batch"):
                break
            if not w.startswith("-"):
                out.append(w)
        return out if name == "find" else out[1:]

    def _only(self, name: str, rest: list[str]) -> tuple:
        """What must not go although find takes only some of what is in there. (): it takes everything."""
        if name != "find":
            pattern = next((w for w in rest if not w.startswith("-")), "")
            return () if pattern in ("", ".", "*", ".*", "^") else ("root", "system", "home", "drive")
        got, no = (), False
        for a, b in zip(rest, [*rest[1:], ""]):
            if a in ("!", "-not"):
                no = True
                continue
            if a in BY_NAME and not no and not _all(b.rpartition("/")[2] if "path" in a or "whole" in a else b):
                if len(re.findall(r"\w", CLASS.sub("", b))) > 1 and not any(fnmatch.fnmatch(x, b) for x in NAMES):
                    return ("root", "system")                    # by a real name: *.tmp, node_modules
                got = ("root", "system", "home", "drive")
            elif a in PICKS or a.startswith("-newer") or a == "-type" and b not in ("f", "d", "f,d", "d,f"):
                got = ("root", "system", "home", "drive")
            elif a in ("-empty", "-nouser", "-nogroup"):
                return ("root", "system") if a == "-empty" and not no else ("root", "system", "home", "drive")
            no = False
        return got

    def _first(self, words, at: str, only=(), here: bool = False, deep: bool = True, folder_means_files: bool = False) -> str:
        """What the first path that must not go stands for. deep: whole folders go, else only the files that a * stands for."""
        for w in (y for x in words for y in _written_out(x)):
            kind, what, everything = self.whole(w, at)
            if what and (deep or everything or folder_means_files) and (not only or kind in only) and (kind != "here" or here and not self.script):
                return what
        return ""

    # ---- what a path means ----
    def path(self, p: str, at: str = "") -> tuple[str, bool]:
        """The path in full as far as that can be known, and whether everything in it is meant (~/*). Relative ones begin at `at`."""
        home = self.homes[0] if self.homes else "/home/me"
        p = p.strip()
        p = re.sub(r"^(\\\\\?\\|(microsoft\.powershell\.core\\)?filesystem::)", "", p, flags=re.I)
        if "%" in p or "$" in p:
            p = re.sub(r"%homedrive%%homepath%|%userprofile%|\$\{?env:(userprofile|home|homepath)\}?|\$\{?HOME(:?[-?=+][^}]*)?\}|\$HOME\b", lambda _: home, p, flags=re.I)
            p = re.sub(r"%(username)%|\$\{?env:username\}?|\$\{?(USER|LOGNAME)\}?(?!\w)", lambda _: home.rsplit("/", 1)[-1], p, flags=re.I)
            p = re.sub(r"%(systemroot|windir)%|\$\{?env:(systemroot|windir)\}?", "C:/Windows", p, flags=re.I)
            p = re.sub(r"%systemdrive%|\$\{?env:systemdrive\}?", "C:", p, flags=re.I)
            p = re.sub(r"%programfiles%|\$\{?env:programfiles\}?", "C:/Program Files", p, flags=re.I)
            p = re.sub(r"%(temp|tmp)%|\$\{?env:(temp|tmp)\}?(?!\w)", lambda _: home + "/AppData/Local/Temp", p, flags=re.I)
            p = re.sub(r"%onedrive%|\$\{?env:onedrive\}?(?!\w)", lambda _: home + "/OneDrive", p, flags=re.I)
            p = re.sub(r"%(local)?appdata%|\$\{?env:(local)?appdata\}?", lambda m: home + "/AppData/" + ("Local" if "local" in m.group(0).lower() else "Roaming"), p, flags=re.I)
            p = re.sub(r"^\$\{?PWD\}?(?!\w)", ".", p)
        if re.match(r"([a-z]:|~|\.{1,2})?\\|[a-z]:/|/?[^/\\]+\\", p, re.I):
            p = p.replace("\\", "/")
        if p.startswith("~"):
            who, _, rest = p[1:].partition("/")
            p = "./" + p if re.search(r"[^\w.-]", who) else (home if not who else posixpath.dirname(home) + "/" + who) + ("/" + rest if rest or p.endswith("/") else "")
        p = p.rstrip("/") or p[:1]
        everything = False
        while True:
            head, cut, last = p.rpartition("/")
            if not last or not _all(last):
                break
            p, everything = head.rstrip("/") or (cut or "."), True
        if not re.match(r"/|[a-z]:|[$%]", p, re.I):
            p = (at.rstrip("/") + "/" if at not in ("", "/") else at) + p if at != "?" else p
        full = posixpath.normpath(p) if p else p
        return re.sub(r"^//+", "/", full), everything

    def whole(self, word: str, at: str = "") -> tuple[str, str, bool]:
        """(kind, words for it, whether a * stands for everything in it) when this path is something that must not go as a whole, else ("", "", False)."""
        i = 0
        word = re.sub(r"\$\(\s*dirname\s+[\"']?([^\"'()\s]+)[\"']?\s*\)", lambda m: posixpath.dirname(m.group(1).rstrip("/")) or ".", word)
        while (i := word.find("$(", i)) >= 0:                  # nobody knows here what it prints
            word = word[:i] + "$(\u2026)" + word[_closing(word, i + 1) + 1:]
            i += 4
        if not word.strip() or word in ("{}", "+", ";", "$_"):
            return "", "", False
        full, everything = self.path(word, at)
        return *self._kind(full, everything or word.rstrip().endswith("/")), everything

    def _kind(self, full: str, inside: bool) -> tuple[str, str]:
        low, (above, _, last) = full.lower(), full.rpartition("/")
        if UNKNOWN.fullmatch(full):                                   # "$DIR/*": if DIR is empty, that is "/*"
            return ("here", f"everything on the disk if {full} is empty (write the path out instead)") if inside else ("", "")
        if full == "/":
            return "root", "the whole system"
        if above in ("", *self.homes) and full.startswith("/") and UNKNOWN.fullmatch(last):
            return "here", f"{'the whole home folder' if above else 'the whole system'} if {last} is empty (write the path out instead)"
        if re.search(r"[*?\[]", above) and full.startswith("/"):       # /home/*/Documents
            names = [(h, "home", "the whole home folder") for h in self.homes] + [(p, "main", f"the whole folder {posixpath.basename(p)}") for p in self.places] + \
                    [(f"{h}/{x}", "main", f"the whole folder {x}") for h in self.homes for x in NAMES]
            for p, kind, what in names:
                if p.count("/") == full.count("/") and all(fnmatch.fnmatchcase(x, y) for x, y in zip(p.split("/"), full.split("/"))):
                    return kind, what
        if re.search(r"[*?\[]", last):
            for folder, names in [("", SYSTEM)] + [(h, NAMES) for h in self.homes] + [(posixpath.dirname(p), [posixpath.basename(p)]) for p in self.places]:
                if above == folder and full.startswith("/") and any(fnmatch.fnmatchcase(x, last) for x in names):
                    return ("main", f"main folders of yours that fit {last}") if folder else ("system", f"system folders that fit {last}")
        if re.match(r"[a-z]:", low):
            if any(low == h.lower() or h.lower().startswith(low.rstrip("/") + "/") for h in self.homes) and len(low) > 3:
                return "home", "a whole home folder"
            if WINDOWS.fullmatch(low):
                return ("home", "a whole home folder") if "/users/" in low else ("system", "the whole system") if len(low) > 3 or low[0] == "c" else ("drive", "a whole drive")
        if low.startswith("//") and full.strip("/").count("/") < 2:
            return "drive", "a whole network drive"
        if full.startswith("/") or re.match(r"[a-z]:", low):
            for h in self.homes:
                if full == h or h.startswith(full.rstrip("/") + "/"):
                    return "home", "the whole home folder"
            for p in self.places:
                if low == p.lower():
                    return "main", f"the whole folder {posixpath.basename(full)}"
            for h in self.homes:
                if low.startswith(h.lower() + "/") and low[len(h) + 1:] in MAIN:
                    return "main", f"the whole folder {full[len(h) + 1:]}"
            if re.fullmatch(r"/(home|Users)(/[^/]+)?|/root", full) and full not in ("/home", "/Users"):
                return "home", "a whole home folder"
            if DRIVES.fullmatch(full):
                return "drive", "a whole drive"
            if full.startswith("/") and (full[1:] in SYSTEM or DEEPER.fullmatch(full)):
                return "system", f"the whole of {full}"
            return "", ""
        if full in (".", "") or re.fullmatch(r"\.\.(/\.\.)*", full):          # nobody knows here where the terminal is
            return "here", "everything in the folder the terminal is in" if full != ".." and not full.startswith("../") else "a folder above the one the terminal is in"
        return "", ""
