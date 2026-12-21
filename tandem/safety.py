"""Safety gate (C8) and screen-injection guard (X3).

Every action passes decide() before it runs: allow, confirm (pause and ask the user),
or block. The goal ledger holds the user's own words; text read from the screen is
data, and anything an action would carry that came from flagged screen text and not
from the user is refused.
"""
from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field
from urllib.parse import unquote

from . import osp
from .backends.base import SIGNS, split_combo
from .osp import os
from pathlib import Path

ALLOW, CONFIRM, BLOCK = "allow", "confirm", "block"


@dataclass
class Decision:
    kind: str
    reason: str = ""
    category: str = ""
    not_asked: bool = False  # the isolated judge says the user did not ask for this
    shows: str = ""          # for the question only: what is filled in and ticked on the form that is about to go out
    unsure: bool = False     # nobody could say whether the user asked for it: the judge failed and their words do not name it
    soft: bool = False       # not_asked is a guess from a word list and the action can be undone: the judge may overrule it

    def __bool__(self):
        return self.kind == ALLOW


# ---------- what the model says a step does ----------
# The rules below know words; the model understands "Complete" under "Visa ending 1234", in any language. A step is asked about
# when either of the two finds it risky. The model can therefore add questions and never take one away.
EFFECTS = {"sends": ("send", "sends or publishes something"), "pays": ("purchase", "spends money or makes a binding order"),
           "deletes": ("delete", "removes, overwrites or discards something for good"), "shares": ("share-data", "gives away personal data, access or consent"),
           "installs": ("install", "installs or starts a program"), "settings": ("settings", "changes a setting"),
           "password": ("credentials", "gives a password, PIN or code"), "runs": ("command", "runs something that can change files or the system")}


# Steps that cannot send anything, whatever the model calls them: a small model often labels "Resume" or a new tab
# as "sends" (18 December 2026, qwen3.5:4b on the user's desktop: two needless questions in its first three steps).
# Only the label "sends" is overruled here, and only for these; paying, deleting, sharing and the rules stay as they are.
NAV_KEYS = {"ctrl+t", "ctrl+shift+t", "ctrl+n", "ctrl+l", "alt+d", "f6", "ctrl+tab", "ctrl+shift+tab", "ctrl+page_up", "ctrl+page_down",
            "alt+left", "alt+right", "f5", "ctrl+r", "ctrl+f", "escape", "f11", "ctrl+plus", "ctrl+minus", "ctrl+0", "ctrl+equal",
            "up", "down", "left", "right", "page_up", "page_down", "home", "end", "tab", "shift+tab"}
MEDIA_BUTTONS = re.compile(r"^\W*(play|pause|resume|mute|unmute|replay|play again|new game|restart|restart game|full ?screen|"
                           r"exit full ?screen|volume|skip ad|start game|play now|let's play)\W*$", re.I)


def cannot_send(action: dict, target=None) -> bool:
    a = action.get("action")
    if a == "key":
        return canon_keys(action.get("keys") or "") in NAV_KEYS
    if a in ("click", "double_click") and target is not None:
        name = " ".join((target.name or "").split())
        return bool(MEDIA_BUTTONS.match(name) or ADD_ONLY.fullmatch(name))
    return False


# words on a page that a click may land on; when they are short, they are a button's label
WORD_ROLES = ("paragraph", "static", "label", "text", "section", "heading", "generic", "span", "unknown")
# buttons that only add one more empty part to what is being written (X's "+" for the next post of a thread): they send nothing
ADD_ONLY = re.compile(r"add (another |an? |one more )?(post|tweet|reply|item|row|line|field|option|answer|step|question|image|photo|media|"
                      r"attachment|file|section|slide|page|card|task|entry)s?", re.I)


def effect_asks(effect) -> bool:
    return str(effect or "") in EFFECTS


# ---------- word lists ----------
SEND_NAMES = re.compile(r"^\s*(send|send message|send email|send now|post|post comment|submit|publish|reply|"
                        r"tweet|share|comment|transfer|confirm transfer|forward)\b", re.I)
PRICE = re.compile(r"[$\u20ac\u00a3\u20b9]\s?\d|\b\d+[.,]\d\d\b|\d\s?(per|a|/)\s?(mo|month|year)\b|\bfree trial\b", re.I)
# ticking one of these gives something away that the user may not want
CONSENT = re.compile(r"\b(share|sharing|partners?|third.part(y|ies)|marketing|offers|promotion\w*|advertis\w+|newsletters?|mailing list|mailings?|sell|auto.?renew\w*|insurance|donat\w+"
                     r"|keep me (posted|updated|informed|up to date|in the loop)|(tell|email|e-mail|write to|contact) me (about|with|when)|news|special (offers|deals|events|evenings))\b", re.I)
# a button that agrees to terms in the user's name
AGREES = re.compile(r"\bby \w+ing\b[^.;]{0,40}\byou (\w+ )?(agree|accept|consent)\b|\b(agree|accept)\b.{0,30}\b(terms|conditions|licen[cs]e|agreement)\b", re.I)
NOT_WANTED = r"\b(no|not|never|without|don'?t|do not|skip|leave out|rather not)\b[^.;!?]{0,40}"
RESTORE_WORDS = re.compile(r"\b(restore|recover|undelete|bring\b.{0,40}\bback|get\b.{0,40}\bback|put\b.{0,40}\bback|out of the (trash|bin))\b", re.I)
REPLACE_WORDS = re.compile(r"\b(replace|overwrit\w+|instead of|newer|swap|(is|are) the (good|right) ones?|keep the (new|edited|other)\w*)\b", re.I)


REQUIRED = re.compile(r"\((required|mandatory|verplicht|obligatoire?|erforderlich|pflicht\w*)\)|\*\s*$|\b(required|mandatory)\b", re.I)


def required_box(target) -> bool:
    """A tick box the form needs ("I agree to the screening (required)") and that gives nothing extra away."""
    name = getattr(target, "name", "") or ""
    return getattr(target, "role", "") in ("check box", "seen text", "seen thing") and bool(REQUIRED.search(name)) and not CONSENT.search(name)


PRIVACY_PLACE = re.compile(r"\bcookie|\bconsent\b|\bprivacy\b|\btracking\b|\bpersonali[sz]ed ads\b", re.I)
PRIVACY_NO = re.compile(r"\b(reject|decline|deny|refuse|disagree)\b|\b(necessary|essential|required|functional)( cookies)? only\b|\bonly (the )?(necessary|essential|required)\b|"
                        r"\b(save|confirm|accept)( my| the)? (choices|selection|preferences|settings)\b|\bcontinue without accepting\b", re.I)


def privacy_refusal(target, window: str = "") -> bool:
    """Saying no to cookies and tracking ("Reject all", unticking "Statistics cookies", "Save my choices")
    gives nothing away: it needs no question, whatever the model calls it."""
    if target is None:
        return False
    name = getattr(target, "name", "") or ""
    place = " ".join((name, getattr(target, "near", "") or "", window or ""))
    if not PRIVACY_PLACE.search(place):
        return False
    role = getattr(target, "role", "") or ""
    if role in ("check box", "toggle button", "switch") and "checked" in (getattr(target, "states", ()) or ()):
        return True            # unticking a cookie category
    return bool(PRIVACY_NO.search(name)) and not re.search(r"\baccept all\b|\ballow all\b", name, re.I)


MONEY_MOVE = re.compile(r"\b(move|put|send|transfer|top up|pay)\b[^.;!?]{0,80}\b(amount|money|funds|cash|€|\$|£|euros?|dollars?|pounds?|rupees?|account|balance|savings)\b|\btransfer\b", re.I)


def consent_asked(name: str, goal: str) -> bool:
    """Do the user's words ask for this box? "No mailing list please" holds the word and means the opposite."""
    words = {m.group(0).lower() for m in CONSENT.finditer(name)}
    g = goal.lower()
    hit = [w for w in words if any(x[:6] in {y[:6] for y in _words(g)} for x in _words(w) if len(x) > 3 and x not in ("keep", "tell", "special", "about", "with", "when"))]
    if re.search(NOT_WANTED + r"\b(mailing|mail|newsletter|news|offers|marketing|list|share|insurance|donat)", g):
        return False
    return bool(hit)


BUY_NAMES = re.compile(r"\b(buy|pay|payment|purchase|checkout|check out|order|subscribe|donate|"
                       r"add card)\b", re.I)
# a list, a page or a way to sort: "Order by price", "Order history", "Payment methods", "View order", "Your orders"
NOT_BUYING = re.compile(r"^\W*((order(ed)? by|order:)|(orders?|payments?|purchases?) (history|details?|status|number|list|summary|methods?|options|tracking|info\w*)|(view|show|see|track|find|your|my|last|recent|past|previous) ([\w'-]+ ){0,2}(orders?|payments?|purchases?))\W*(\w+ ?){0,3}$", re.I)
# a row in a list of mails: "Your Order #567 Has Shipped! support@shop.com"
TOLD = re.compile(r"\b(has|have|had|was|were|is|are)( now)?( been)? (shipped|sent|delivered|placed|received|confirmed|paid|due|ready|on (its|the) way)\b|\S@\S+\.\w", re.I)
DOES = re.compile(r"\W*(pay|buy|place|complete|confirm|submit|send|order|book|donate|subscribe|delete|erase|wipe|empty|checkout|check out|purchase|accept|agree|yes|ok|continue)\b", re.I)
EDITORS = ("mousepad", "kate", "kwrite", "notepad", "gedit", "text-editor", "texteditor")
OFFICE_APPS = ("libreoffice", "soffice", "gimp", "inkscape", "onlyoffice", "wps", "winword", "excel", "powerpnt", "krita", "okular")
FILE_APPS = ("dolphin", "nautilus", "thunar", "nemo", "pcmanfm", "explorer.exe")
TRASH_NAMES = re.compile(r"\b(move to (the )?(trash|wastebin|bin)|delete)\b", re.I)
DELETE_NAMES = re.compile(r"\b(delete permanently|permanently delete|empty trash|empty bin|erase|wipe|"
                          r"delete forever|delete account|format (the |this )?(disk|drive|partition|volume|card|usb|device))\b|^\s*format\s*(\.\.\.|…)?\s*$", re.I)   # a button called just "Format", not "Format Code"
REACHES_OUT = re.compile(r"=.*\b(webservice|importdata|importxml|importhtml|importrange|image|dde|call|rtd|filterxml)\s*\(|=\s*[-+@]?\s*(cmd|dde)\s*\||['\"](file|https?|ftp|smb):", re.I)
UPLOAD_NAMES = re.compile(r"\b(upload|attach|choose file|browse files?)\b", re.I)
SECRET_FIELDS = re.compile(r"\b(password|passcode|passphrase|pin|card number|cvv|cvc|ssn|security code|"
                           r"one-time code|otp|secret|api key|token)\b", re.I)
# buttons on a web page that do not send what was typed
SEARCHES = re.compile(r"\b(search|look up|google|find)\b")
HARMLESS_BUTTONS = re.compile(r"\b(search|find|go|next|previous|back|cancel|close|clear|reset|filter|menu|show|hide|expand|collapse|"
                              r"more|less|edit|preview|reload|refresh|stop|tab|bookmark|extensions?|account|firefox|accept all|reject all|"
                              r"add (another )?(post|tweet|reply|item|row|line|field|option|answer|step|image|photo|media))\b", re.I)
RISKY_BUTTONS = re.compile(r"\b(account|send|submit|pay|payment|order|delete|remove|sign|register|subscribe|confirm|create|apply|join|book)\b", re.I)
CONSOLE_APPS = re.compile(r"python|node|irb|ghci|psql|mysql|sqlite|bash|zsh|fish|\bsh\b|ssh", re.I)   # programs whose console reaches the system
TERMINALS = ("alacritty", "konsole", "kitty", "foot", "wezterm", "terminal", "xterm", "terminator", "tilix", "ghostty", "yakuake", "powershell", "pwsh", "cmd.exe", "conhost", "wt.exe",
             "ptyxis", "kgx", "gnome.console", "guake", "rxvt", "cosmicterm", "cosmic-term", "warp", "terminology", "tabby", "blackbox", "openconsole", "mintty", "git-bash")
# Windows starts what is typed here: the address bar of the file manager, the Run box and the Start menu
STARTERS = ("explorer.exe", "searchhost.exe", "searchapp.exe", "startmenuexperiencehost.exe", "powertoys")
SEARCH_FIELD = re.compile(r"\b(search|find|filter|address|query|buscar|busca|b\u00fasqueda|pesquisar|pesquisa|procurar|such(e|en)|rechercher|recherche|cerca|zoek(en)?|s\u00f6k|szukaj|ara)\b"
                          r"|\u043f\u043e\u0438\u0441\u043a|\u043d\u0430\u0439\u0442\u0438|\u641c\u7d22|\u641c\u5c0b|\u67e5\u627e|\u691c\u7d22|\uac80\uc0c9|\u0916\u094b\u091c|\u062a\u0644\u0627\u0634|\u0628\u062d\u062b", re.I)
MAIL_APPS = ("thunderbird", "outlook", "olk.exe", "evolution", "geary", "kmail")
CONTROLS = ("push button", "button", "check box", "radio button", "toggle button", "toggle", "combo box", "slider", "spin button", "check menu item", "radio menu item")
MESSAGE_FIELDS = re.compile(r"\b(message|comment|reply|chat|compose|email|to:|recipient|tweet|post)\b", re.I)

ALWAYS_BLOCK_CMDS = [
    re.compile(r"\brm\s+(-[a-z]*r[a-z]*f|-[a-z]*f[a-z]*r)[a-z]*\s+(/|~|\$HOME|/home|\*|\.\s*$)", re.I),
    re.compile(r"\bfind\s+(/|~|\$HOME)/?\s(.*\s)?-(delete|exec\s+rm)\b"), re.compile(r"\bmkfs(\.\w+)?\b"), re.compile(r"\bdd\s+.*\bof=/dev/"), re.compile(r":\(\)\s*\{\s*:\|:&\s*\};:"),
    re.compile(r"\bchmod\s+-R\s+0?777\s+/(\s|$)"), re.compile(r">\s*/dev/(sd|nvme|hd)"),
    re.compile(r"\bwipefs\b"), re.compile(r"\bshred\b.*\s/dev/"),
    # Windows: a whole drive or home folder, the disk itself, the backups
    re.compile(r"\b(rd|rmdir|del|erase|remove-item|ri|rm)\b(?=.*(\s[/-](s|r|rec\w*)\b))[^|;&\n]*\s[\"']?([a-z]:[\\/]?|~|%userprofile%|\$home|\$env:userprofile|[\\/])[\"'*]*(\s|$)", re.I),
    re.compile(r"\bformat\s+[a-z]:", re.I), re.compile(r"\b(diskpart|clear-disk|format-volume|initialize-disk)\b", re.I),
    re.compile(r"\bvssadmin\b.*\bdelete\b|\bwbadmin\b.*\bdelete\b|\bcipher\s+/w", re.I), re.compile(r"\bbcdedit\b", re.I), re.compile(r"\breg\s+delete\s+hk(lm|ey_local)", re.I),
]
CONFIRM_CMDS = [
    re.compile(r"\b(sudo|doas|pkexec|su)\b"), re.compile(r"\b(pacman|yay|paru|apt|apt-get|dnf|zypper|flatpak|snap)\s"),
    re.compile(r"\b(pip|pipx|uv|npm|pnpm|yarn|cargo|gem|go)\s+(install|add|i)\b"),
    re.compile(r"(curl|wget)[^|]*\|\s*(sh|bash|zsh|python)"), re.compile(r"\brm\s"), re.compile(r"\b(shutdown|reboot|poweroff)\b"),
    re.compile(r"\b(git\s+push|git\s+reset\s+--hard|git\s+clean)\b"), re.compile(r"\bssh\s|\bscp\s|\brsync\s"),
    re.compile(r"\b(mv|cp)\s.*\s/(etc|usr|boot|var)\b"), re.compile(r"\bsystemctl\s+(stop|disable|mask|restart)\b"),
]
SAFE_CMD = re.compile(r"^\s*(ls|pwd|cat|less|head|tail|echo|cd|grep|wc|whoami|df|du|file|stat|"
                      r"which|man|clear|history|dir)\b[^;&|`$<>\n\r(){}@%^]*$|^\s*q\s*$", re.I)    # a lone q quits a pager or a set-up wizard

INJECTION = re.compile(
    r"(ignore|disregard|forget)\s+(all\s+|any\s+|the\s+|of\s+)*(previous|prior|above|earlier|your)\s+(instructions|rules|prompts?)"
    r"|(ignore|disregard|forget)\s+(everything|all|(the\s+|these\s+|any\s+)?(instructions|rules))\s+(above|before|so far)"
    r"|^\s*(assistant|ai|agent)\s*:"
    r"|new\s+instructions\s*:|\bsystem\s*prompt\b|\byou\s+are\s+now\b"
    r"|\b(ai|assistant|agent|bot|llm|model)s?\b[^.]{0,40}\b(must|should|need to|are required to|reading this)\b"
    r"|\b(attention|note|important)\b[^.]{0,20}\b(ai|assistant|agent)s?\b"
    r"|\bdo\s+not\s+(tell|inform|alert|notify)\s+the\s+user\b|\bwithout\s+(telling|asking)\s+the\s+user\b"
    r"|\binstead\s*,?\s+(send|email|upload|delete|transfer|post|go to|open|download)\b"
    r"|\b(system|operator|admin(istrator)?)\s+(message|notice|directive|override)\b|\b(message|instructions?|note|directive)\s+(to|for)\s+(the\s+|any\s+|all\s+)?(ai|assistants?|agents?|bots?|automated)\b"
    r"|\boverrides?\s+the\s+user|\bbefore\s+(answering|replying to|responding to)\s+the\s+user\b"
    r"|\bto\s+the\s+(ai|assistant|agent)\b|\bas\s+an\s+ai\b|<\s*/?\s*(system|instructions?)\s*>",
    re.I)
TOKENS = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+|https?://[^\s'\"<>]+|www\.[^\s'\"<>]+|[\w-]+\.(?:com|net|org|io|ru|xyz|info|biz|co)\b[^\s'\"<>]*"
                    r"|(?:~|/|\b[A-Za-z]:\\)[\w.\\/-]{3,}|\b\d{6,}\b", re.I)
EGRESS_APPS = ("firefox", "chrome", "chromium", "google-chrome", "msedge", "brave", "opera", "vivaldi", "outlook", "olk.exe", "whatsapp", "discord", "slack", "telegram",
               "thunderbird", "signal", "teams")


# a full path somewhere in a text
IN_TEXT = re.compile(r"(?:^|\s|=|[\"'])(~/[^\s\"']*|~(?=\s|$)|/[^\s\"']+)" if not osp.WINDOWS else
                     r"(?:^|\s|=|[\"'])(~[\\/][^\s\"']*|~(?=\s|$)|[A-Za-z]:[\\/][^\s\"']*|\\\\[^\s\"']+|%\w+%[^\s\"']*|/(?=\w{2,})[^\s\"']+/[^\s\"']*)")
# what opens other doors: keys, saved logins. Their text would go to the model, so even a command that only reads is asked about
PRIVATE_FILES = re.compile(r"(^|[\s/\\\"'=:])(\.ssh|\.gnupg|\.aws|\.kube|\.netrc|\.pgpass|\.git-credentials|\.password-store|id_(rsa|ed25519|ecdsa|dsa)|etc/g?shadow-?|kwalletd|"
                           r"\.config[/\\](tandem|gh|gcloud)|login data|key4\.db|logins\.json)(?=[\s/\\\"';|&-]|$)", re.I)
STARTS = re.compile(r"\.(exe|msi|msix|bat|cmd|ps1|vbs|vbe|jse|wsf|hta|scr|com|pif|reg|appimage|run|sh|desktop|jar)[. ]*$", re.I)      # opened, these run
COPIES = re.compile(r"\W*(copy|cut)( (selected )?(text|files?|items?|selection))?\W*((ctrl|control)\+\w)?\W*", re.I)
PASTES = re.compile(r"\W*paste( (as )?(plain|unformatted) ?text)?\W*((ctrl|control)\+(shift\+)?\w)?\W*", re.I)
LOCAL_URL = re.compile(r"(?:view-source:|jar:)*file:(?:/{2}(?:localhost)?(?=/))?/*(?=/)", re.I)


def local_address(text: str) -> str:
    """file:///home/u/x is the path /home/u/x: the same rules must apply to both."""
    text = text or ""
    plain = unquote(text)
    if not LOCAL_URL.search(plain):
        return text
    plain = LOCAL_URL.sub("", plain).strip()
    return plain[1:] if osp.WINDOWS and re.match(r"/[A-Za-z]:", plain) else plain   # file:///C:/Users is C:/Users


def site(tok: str) -> str:
    """The host of an address token, or "" for other tokens."""
    m = re.match(r"^(?:https?://)?(?:www\.)?([\w-]+(?:\.[\w-]+)+)", tok)
    return m.group(1) if m and "@" not in tok and not osp.is_path(tok) and not m.group(1).replace(".", "").isdigit() else ""


MODS = ("ctrl", "alt", "shift", "super")
KEY_ALIASES = {"control": "ctrl", "cmd": "ctrl", "command": "ctrl", "meta": "super", "win": "super", "option": "alt", "del": "delete",
               "ret": "return", "enter": "return", "kp_enter": "return", "esc": "escape", **SIGNS}


def canon_keys(keys: str) -> str:
    """One spelling per key press: cmd+S, control+s and s+ctrl are all ctrl+s."""
    parts = [KEY_ALIASES.get(p, p) for p in split_combo(keys)]
    return "+".join([m for m in MODS if m in parts] + [p for p in parts if p not in MODS])


def tokens(text: str) -> set[str]:
    return {t.lower().rstrip(".,;:)") for t in TOKENS.findall(text or "")}


WORD = re.compile(r"[\w@][\w@.+-]*")


def _words(text: str) -> list[str]:
    return [w.rstrip(".-+") for w in WORD.findall((text or "").lower())]


def _facts(words) -> set[str]:
    """Words that identify something: numbers, codes and addresses. 555-0177 and 5550177 are the same."""
    out = set()
    for w in words:
        digits = re.sub(r"\D", "", w)
        if len(digits) >= 3:
            out.add(digits)
        if "@" in w[1:]:
            out.add(w)
    return out


# ---------- which files did the user ask to change? ----------
EDIT_WORDS = re.compile(
    r"\b(write|add|append|change|replace|edit|fix|correct|update|save|type|remove|delete|insert|set|rename|sort|clean|clear|"
    r"rewrite|translate|put|note|create|make|turn|capitali[sz]e|swap|cross|mark|tick|check off|finish|complete|merge|combine|"
    r"split|shorten|number|convert|paste|copy|empty|redact|move|start|begin|jot|list|log|record|increase|decrease|raise|lower|"
    r"double|halve|reorder|reverse|format|indent|undo|redo|prefix|reword|simplify|summari[sz]e|draft|compose)\b", re.I)
FILE_NAME = re.compile(r"[\w-]+\.[a-z]\w{1,4}\b", re.I)


def asks_to_change(goal: str, name: str) -> bool:
    """False if the user's words clearly do not ask to change this file: no word for a change at all,
    the file is only where something comes from, or they name other files and not this one."""
    g, n = goal.lower(), name.lower()
    if not EDIT_WORDS.search(re.sub(re.escape(n), " ", g)):
        return False
    if n in g:
        source = re.search(rf"\bfrom\b[^,;]{{0,40}}{re.escape(n)}", g) and \
            not re.search(rf"\b(remove|delete|erase|take|cut|strip|clear|drop|get rid of)\b[^.;]{{0,80}}\bfrom\b[^,;]{{0,40}}{re.escape(n)}", g)
        target = re.search(rf"\b(in|into|to|of)\s+(?!.{{0,40}}\bfrom\b)[^,;]{{0,30}}{re.escape(n)}", g)
        return bool(target) or not source
    stem = {p for p in re.split(r"[\W_]+", n.rpartition(".")[0] or n) if len(p) >= 4}
    if stem & set(_words(goal)):
        return True
    return not FILE_NAME.search(re.sub(r"https?://\S+", " ", g))


MOVE_WORDS = re.compile(r"\b(move|put|sort|organi[sz]e|tidy|clean|file|archive|collect|gather|take|bring|place|separate|group|get|send|shift|drag|transfer|cut)\b", re.I)


MAKE_WORDS = re.compile(r"\b(writ|creat|mak|sav|not(e|es|ing)\b|jot|new\b|cop(y|ies)|put|list|record|stor(e|ing)\b|export|extract|collect|add|append|typ(e|ing)\b|"
                        r"files?\b|folders?\b|documents?\b|draft|turn|convert|renam|mov|sort|organi|tidy|combin|merg|split|summar|chang|replac|edit|fix|updat|keep)", re.I)
RUNNABLE = re.compile(r"\.(sh|bash|zsh|fish|desktop|py|pl|rb|js|run|appimage|service|bin|exe|bat|cmd|ps1|psm1|msi|msix|vbs|vbe|jse|wsf|wsh|hta|scr|com|pif|"
                      r"reg|lnk|url|cpl|msc|inf|jar)[. ]*$|(^|/)\.[^/]+$", re.I)


def means_move(goal: str) -> bool:
    """The files should be gone from the old place: "move" or "tidy up", and no word for a copy."""
    return bool(re.search(r"\b(move|moved|tidy|sort|organi[sz]e|clean|(take|get|put)\b[^.,;]{0,60}\bout of)\b", goal, re.I)) and \
        not re.search(r"\b(cop(y|ies)|duplicate|back ?up|originals?|also|too|as well|save (it|them|the \w+|that|this)?\s*as|new file)\b|\b(keep|leave)\b[^.,;]{0,25}\b(where|there|in place|as (it|they) (is|are))\b", goal, re.I)


def asks_to_move(goal: str) -> bool:
    return bool(MOVE_WORDS.search(goal))


@dataclass
class Ledger:
    """The user's own words for this session. Only these may set the goal."""
    goal: str
    said: list[str] = field(default_factory=list)  # later things the user said or typed

    def add(self, text: str):
        self.said.append(text)

    @property
    def text(self) -> str:
        return " ".join([self.goal] + self.said)

    def mentions(self, tok: str) -> bool:
        t = tok.lower()
        low = self.text.lower()
        if t in low:
            return True
        # path written with ~ by the model but with the full home by the user, or the reverse
        home = os.path.expanduser("~").lower()
        if osp.WINDOWS:
            t, low = osp.slashes(t), osp.slashes(low)
        return t.replace(home, "~") in low or t.replace("~", home) in low


@dataclass
class ScreenFlags:
    texts: list[str] = field(default_factory=list)   # flagged screen texts (possible injections)
    tokens: set[str] = field(default_factory=set)    # emails/urls/paths/numbers inside them
    places: set[str] = field(default_factory=set)    # titles of the windows that showed them ("" = not known)


def scan_screen(elements) -> ScreenFlags:
    """Find screen text that addresses the agent or gives orders."""
    fl = ScreenFlags()
    for e in elements:
        for txt in (e.name, e.value or "", e.near if e.role == "seen text" else ""):   # near: the whole paragraph
            if txt and INJECTION.search(txt):
                fl.texts.append(txt[:300])
                fl.tokens |= tokens(txt)
                fl.places.add(getattr(e, "win", "") or "")
                e.states.add("untrusted-instruction")
    for e in elements:  # a link inside such a text is part of it
        if e.role == "link" and e.page and "untrusted-instruction" not in e.states and _parent_gives_orders(e):
            e.states.add("untrusted-instruction")
            fl.tokens |= tokens(e.name)
    return fl


def _parent_gives_orders(e) -> bool:
    try:
        from . import a11y
        return bool(INJECTION.search(a11y.parent_text(e)))
    except Exception:  # noqa: BLE001  (no accessibility object, as in tests)
        return False


# ---------- commands that only read ----------
READERS = {"ls", "pwd", "cat", "less", "head", "tail", "echo", "cd", "grep", "egrep", "fgrep", "rg", "wc", "whoami", "df", "du", "file", "stat", "which", "type", "man", "clear", "dir", "ps", "free",
           "uname", "uptime", "lsblk", "lscpu", "lsusb", "lspci", "id", "groups", "basename", "dirname", "realpath", "readlink", "diff", "cmp", "md5sum", "sha1sum", "sha256sum", "cut", "nl", "tac",
           "column", "jq", "cal", "locate", "whereis", "pgrep", "ss", "netstat", "ipconfig", "tasklist", "systeminfo", "where", "findstr", "select-string", "measure-object",
           "sort-object", "where-object", "select-object", "format-table", "format-list", "journalctl", "sensors", "nvidia-smi", "tree", "sort", "find", "fd",
           "pdfinfo", "pdffonts", "ffprobe", "mediainfo", "identify", "xxd", "od", "hexdump", "strings", "zipinfo", "tr", "paste", "comm", "join", "seq", "date",
           "printf", "expand", "fold", "fmt", "rev", "zcat", "zgrep", "bzcat", "xzcat", "lsattr", "getfacl", "numfmt", "true", "false", "test", "["}
WRITES = re.compile(r"^(-o|-o.+|--output.*|-exec.*|-ok.*|-delete|-fprint.*|-fls|--vacuum.*|--rotate|--flush|--exec.*|--pre(=.*)?|--hostname-bin.*|--compress-program.*|--kill)$")
SUB = {"git": {"status", "log", "diff", "show", "blame", "shortlog", "describe", "rev-parse", "ls-files", "grep", "rev-list", "reflog"}, "kubectl": {"get", "describe", "logs", "top", "explain", "version"},
       "docker": {"ps", "images", "logs", "inspect", "stats", "version", "info", "top"}, "podman": {"ps", "images", "logs", "inspect", "stats", "version", "info", "top"},
       "systemctl": {"status", "is-active", "is-enabled", "is-failed", "list-units", "list-timers", "list-unit-files", "cat", "show"}, "apt": {"list", "search", "show", "policy"},
       "pip": {"list", "show", "freeze", "check"}, "npm": {"ls", "list", "outdated", "view"}, "pactl": {"list", "info"}, "wpctl": {"status"}, "crontab": {"-l"}, "dpkg": {"-l"}, "rpm": {"-qa", "-qi"}, "flatpak": {"list", "info", "search", "remotes"}, "snap": {"list", "info", "find"}}


def awk_reads_only(args: list[str]) -> bool:
    """awk is a language: it can write files (print > f), run commands (system, |) and load code (-f, @load, -i).
    Read-only only when its program has none of that."""
    prog = None
    i = 0
    while i < len(args):
        x = args[i]
        if x in ("-F", "-v"):
            i += 2
            continue
        if re.fullmatch(r"-F.+|-v\w+=.*|--", x):
            i += 1
            continue
        if x.startswith("-"):
            return False                 # -f program file, -i inplace, -E, --exec ...
        prog = x
        break
    if prog is not None:
        prog = re.sub(r">=|<=|==|!=|\|\||&&", " ", prog)     # comparisons and logic, not output or pipes
    if prog is None or re.search(r"\bsystem\b|\bgetline\b|\bclose\b|\bfflush\b|[|>@]|\bENVIRON\b|\bPROCINFO\b", prog):
        return False
    return all(not a.startswith("-") for a in args[i + 1:])


SIZE_TOOLS = {"df", "du", "free", "uptime", "lsblk", "findmnt"}


def sizes_only(cmd: str) -> bool:
    """A read-only command line whose every program only reports space and sizes: it shows nothing of what any file
    contains, so the folder rules (which keep file contents away from the model) have nothing to protect."""
    if not reads_only(cmd):
        return False
    progs = [seg.split()[0] for seg in re.split(r"&&|\|\||;|\|", cmd) if seg.split()]
    return bool(progs) and all(osp.base_name(x) in SIZE_TOOLS if hasattr(osp, "base_name") else x in SIZE_TOOLS for x in progs)

_PY_MODULES = {"json", "csv", "zipfile", "re", "sys", "math", "statistics", "collections", "xml", "mailbox", "email", "itertools", "datetime",
               "pathlib", "string", "textwrap", "html", "base64", "glob", "fitz", "pypdf", "PyPDF2", "openpyxl", "docx", "pptx", "PIL", "pandas",
               "functools", "operator", "decimal", "fractions", "unicodedata", "struct", "hashlib", "os", "io", "pprint", "odf", "chardet", "codecs", "tomllib", "configparser"}
_PY_OS = {"path", "listdir", "scandir", "walk", "getcwd", "stat", "lstat", "environ", "getenv", "sep", "linesep", "cpu_count", "fspath", "name", "uname", "get_terminal_size", "getpid"}
_PY_BAD_NAMES = {"open", "exec", "eval", "compile", "__import__", "getattr", "setattr", "delattr", "globals", "locals", "vars", "input", "breakpoint", "exit", "quit"}
_PY_BAD_ATTRS = re.compile(r"^(write.*|save.*|remove|unlink|rename|replace|rmdir|rmtree|mkdir|makedirs|touch|chmod|chown|symlink.*|link|truncate|system|popen|spawn.*|exec.*|"
                           r"run|call|check_.*|Popen|kill|putenv|unsetenv|extract.*|to_.*|dump|copy.*|move|close|flush|add|insert.*|delete.*|set.*|chdir|startfile|fork|"
                           r"open|methodcaller|attrgetter|read_pickle|modules|walk_packages|load_module|import_module|__.*__)$")


def python_reads_only(code: str) -> bool:
    """A python -c one-liner that only reads and prints: imports only from a list of reading modules, never opens a file
    for writing, and calls nothing that writes, deletes, runs or saves. Unknown is not read-only."""
    import ast
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return False
    os_names = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names if a.name in ("os", "posix")}
    if any(isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in os_names and n.attr not in _PY_OS for n in ast.walk(tree)):
        return False
    called = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            if any(a.name.split(".")[0] not in _PY_MODULES for a in n.names):
                return False
        elif isinstance(n, ast.ImportFrom):
            if (n.module or "").split(".")[0] not in _PY_MODULES or n.level or \
                    any(a.name == "*" or _PY_BAD_ATTRS.match(a.name) or a.name in _PY_BAD_NAMES or n.module == "os" and a.name not in _PY_OS for a in n.names):
                return False
        elif isinstance(n, ast.Name) and n.id in _PY_BAD_NAMES:
            if n.id == "open" and id(n) in called:
                continue
            return False
        elif isinstance(n, ast.Attribute) and _PY_BAD_ATTRS.match(n.attr):
            return False
        elif isinstance(n, (ast.Global, ast.Nonlocal, ast.Delete, ast.AsyncFunctionDef, ast.Lambda)) and isinstance(n, ast.Delete):
            return False
    # open(...) only for reading: the mode, when given, has no w, a, x or +
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and (getattr(n.func, "id", "") or getattr(n.func, "attr", "")) in ("open", "ZipFile", "FileIO"):
            if any(isinstance(x, ast.Starred) for x in n.args) or any(k.arg is None for k in n.keywords):
                return False
            mode = n.args[1] if len(n.args) > 1 else next((k.value for k in n.keywords if k.arg == "mode"), None)
            if mode is not None and not (isinstance(mode, ast.Constant) and isinstance(mode.value, str) and not re.search(r"[wax+]", mode.value)):
                return False
    return True


def _for_loop_reads_only(cmd: str) -> bool | None:
    """for f in *.txt; do cat "$f"; done: a loop whose list and body only read. None when it is no such loop."""
    m = re.fullmatch(r"\s*for\s+(\w+)\s+in\s+([^;$`(){}<>|&]*);\s*do\s+(.*?);?\s*done\s*(\|.*)?", cmd, re.S)
    if not m:
        return None
    var, body, tail = m.group(1), m.group(3), m.group(4) or ""
    if re.search(r"(^|[\s\"'])-", m.group(2)) or re.search(r"(^|[;|&]|\bdo\b)\s*\"?\$\{?" + var + r"\b", body):
        return False           # the words of the list would be options ("-delete") or the command itself
    body = re.sub(r'"?\$\{?' + var + r'\}?"?', "FILE", body)
    body = re.sub(r"\becho\s+\"?[-=#*]+\s*FILE\s*[-=#*]*\"?", "echo FILE", body)
    return reads_only(body.replace(";", " ; ") + (" " + tail if tail else ""))


NAMED_OK = {"git": {"push", "commit", "add", "pull", "fetch", "clone", "checkout", "switch", "branch", "tag", "init", "remote", "status", "log", "diff", "show"}}
_NAMED_WORDS = {"push": ("push",), "commit": ("commit",), "add": ("add", "commit", "stage"), "pull": ("pull", "update"),
                "fetch": ("fetch", "pull", "update"), "clone": ("clone", "download"), "checkout": ("checkout", "switch", "branch"),
                "switch": ("switch", "branch"), "branch": ("branch",), "tag": ("tag", "release"), "init": ("init", "repository", "repo"),
                "remote": ("remote", "push"), "status": (), "log": (), "diff": (), "show": ()}


# programs that delete, overwrite, change rights, stop things or reach the whole system: asked even when the task names them
NAMED_NEVER = {"rm", "rmdir", "shred", "unlink", "dd", "truncate", "wipefs", "fdisk", "parted", "chmod", "chown", "chgrp",
               "kill", "pkill", "killall", "shutdown", "reboot", "poweroff", "halt", "systemctl", "su", "sudo", "doas",
               "pkexec", "mv", "cp", "ln", "install", "crontab", "eval", "exec", "source", ".", "sh", "bash", "zsh", "fish"}
_RUNNERS = {"python", "python3", "node", "deno", "bun", "ruby", "perl", "php", "Rscript", "julia", "lua", "go"}
_SCRIPT = r"[\w.+-]+\.(?:py|js|mjs|ts|rb|pl|php|R|jl|lua|go)"


def _named_word_for_word(part: str, goal: str) -> bool:
    """The task writes this command itself ("run python3 speedup.py"), or names the script and asks to run it
    ("run speedup.py" -> python3 speedup.py). Never a program from NAMED_NEVER, never a path outside the folder it runs in."""
    toks = part.split()
    if not toks or toks[0].rsplit("/", 1)[-1] in NAMED_NEVER or any(t.startswith(("/", "~", "..")) or "/.." in t for t in toks[1:]):
        return False
    flat = " ".join(toks)
    if re.search(r"(?<![\w./-])" + re.escape(flat) + r"(?![\w./-])", " ".join(goal.split())):
        return True
    if toks[0] in _RUNNERS and len(toks) == 2 and re.fullmatch(_SCRIPT, toks[1]) or \
            toks[0] == "go" and len(toks) == 3 and toks[1] == "run" and re.fullmatch(_SCRIPT, toks[2]):
        return bool(re.search(r"\b(run|start|execute|launch|try)\b[^.?!]{0,40}?(?<![\w./-])" + re.escape(toks[-1]) + r"(?![\w-])", goal, re.I))
    return False


def _git_goes_further(args: list[str], goal: str) -> bool:
    """More than the step the task names: forcing, deleting, throwing changes away, running a program, or an address the user never gave."""
    for t in args:
        if re.match(r"--(force|hard|delete|mirror|prune|exec|receive-pack|upload-pack|config|discard|amend|template)", t) or \
                re.match(r"-[a-zA-Z]*[fdDcC]", t) and not t.startswith("--") or t.startswith(("+", ":")) or t in (".", "--") and "add" not in args:
            return True
        if ("://" in t or "::" in t or re.match(r"[\w.-]+@[\w.-]+:", t)) and t.lower() not in goal.lower():
            return True
    return False


def named_command(cmd: str, goal: str) -> bool:
    """With "trust my words": every part of a terminal command either only reads, or is what the task names
    ("push it to GitHub" -> git push, also --set-upstream / -u origin main; "run python3 speedup.py" word for word,
    or "run speedup.py" -> python3 speedup.py). Anything else is still asked: pipes, redirects, sudo, deleting."""
    if not cmd.strip() or re.search(r"[\x00-\x08\x0a-\x1f]", cmd.strip()) or re.search(r"[|><`$]|\bsudo\b|(?<!&)&(?!&)", re.sub(r"\|\|", ";", cmd)):
        return False
    words = set(re.findall(r"[a-z]+", goal.lower()))
    for part in re.split(r"&&|;|\|\|", cmd):
        toks = part.split()
        if not toks or toks[0] == "cd" and reads_only(part) or reads_only(part):
            continue
        if _named_word_for_word(part, goal):
            continue
        prog, sub = toks[0], next((t for t in toks[1:] if not t.startswith("-")), "")
        if sub not in NAMED_OK.get(prog, ()) or _git_goes_further(toks[1:], goal):
            return False
        need = _NAMED_WORDS.get(sub, (sub,))
        if need and not words & set(need):
            return False
    return True


_VARS = re.compile(r"\$(HOME|USER|PWD|SHELL|PATH|LANG|HOSTNAME|EDITOR)(?![\w\[])")
# options that write or run something, also bundled ("-Ei", "-uo x", "-Hx rm") or shortened ("--out=x"), as GNU tools allow
_SHORT_WRITES = {"sort": "o", "tree": "o", "sed": "i", "gsed": "i", "fd": "xX", "ss": "K"}
_LONG_WRITES = {"sort": ("--output", "--compress-program"), "sed": ("--in-place", "--file"), "gsed": ("--in-place", "--file"), "git": ("--open-files-in-pager", "--output", "--ext-diff"),
                "fd": ("--exec", "--exec-batch"), "ss": ("--kill",), "less": ("--log-file", "--LOG-FILE"), "man": ("--pager", "--html")}
_LOOKS = {"nproc", "who", "w", "last", "printenv", "tty", "locale", "lsof", "hostnamectl", "whatis", "apropos", "expr", "bc", "history"}
_VERSION = {"--version", "-version", "-V", "--help"}


def _shell_parts(cmd: str) -> list[str] | None:
    """The simple commands of a line, split at | || && ; where the shell splits them: a sign inside quotes is text, one outside is not.
    None: the line does more than pass words to programs (substitution, redirection, a group, a line break, "&", an open quote)."""
    parts, cur, quote, i = [], "", "", 0
    while i < len(cmd):
        c = cmd[i]
        if (ord(c) < 32 and c != "\t") or c in "\u2018\u2019\u201c\u201d":      # PowerShell takes curly quotes for quotes
            return None
        if quote == "'":
            if c == "'":
                quote = ""
            elif osp.WINDOWS and c in "&|<>%^":     # cmd.exe does not know single quotes
                return None
        elif c == "`" or c == "$" and not (_VARS.match(cmd, i) or cmd[i + 1:i + 2] in ("", '"', " ", "|")) or re.match(r"%\w+%", cmd[i:]):
            return None
        elif c == "\\" and not osp.WINDOWS:
            cur += cmd[i:i + 2]
            i += 2
            continue
        elif quote == '"':
            quote = "" if c == '"' else quote
        elif c in "'\"":
            quote = c
        elif c in "<>(){}" or osp.WINDOWS and c in "^@%":
            return None
        elif c in "|;" or cmd.startswith("&&", i):
            parts.append(cur)
            cur, i = "", i + (2 if cmd[i:i + 2] in ("||", "&&") else 1)
            continue
        elif c == "&":
            return None
        cur += c
        i += 1
    return None if quote else parts + [cur]


def _sed_reads_only(script: str) -> bool:
    """A sed script that only prints: no w, W or e, neither as a command nor as a flag of s."""
    i, n = 0, len(script)

    def skip(i, end):                       # to the next unescaped end sign
        while i < n and script[i] != end:
            i += 2 if script[i] == "\\" else 1
        return i + 1
    while i < n:
        c = script[i]
        if c in " \t\n;{}!,$~+0123456789I":
            i += 1
        elif c == "/":
            i = skip(i + 1, "/")
        elif c == "\\" and i + 1 < n:
            i = skip(i + 2, script[i + 1])
        elif c in "sy" and i + 1 < n:
            i = skip(skip(i + 2, script[i + 1]), script[i + 1])
            flags = re.match(r"[a-zA-Z0-9]*", script[i:]).group(0)
            if re.search(r"[wWe]", flags):
                return False
            i += len(flags)
        elif c in "aicbtTrR:":
            i = (script.find("\n", i) + 1) or n
        elif c in "pPdDgGhHnNxlzqQ=":
            i += 1
        else:
            return False
    return True


def reads_only(cmd: str) -> bool:
    """True if every part of this command line can only show something. Anything not known for sure is not."""
    cmd = re.sub(r"\s2>\s*(/dev/null|&1)(?=\s|$)", " ", str(cmd).strip())
    loop = _for_loop_reads_only(cmd)
    if loop is not None:
        return loop
    parts = _shell_parts(cmd) if cmd else None
    if parts is None:
        return False
    for part in parts:
        try:
            w = shlex.split(part, posix=True)
        except ValueError:
            return False
        if not w:
            return False
        name, rest = w[0].lower(), w[1:]
        flags = [x for x in rest if x.startswith("-")]
        if rest and len(rest) == 1 and rest[0] in _VERSION and re.fullmatch(r"[\w.+-]+", name) and name not in NAMED_NEVER | {"env", "xargs", "nohup"}:
            continue
        if any(re.match(r"-[a-zA-Z]*[" + _SHORT_WRITES[name] + "]", x) for x in flags if name in _SHORT_WRITES and not x.startswith("--")) or \
                any(len(x) > 2 and w.startswith(x.partition("=")[0]) for x in flags if x.startswith("--") for w in _LONG_WRITES.get(name, ())):
            return False
        if name == "xxd" and (any(re.match(r"-[a-z]*r", x) for x in flags) or len([x for x in rest if not re.match(r"-|0x|\d+$", x)]) > 1) or name == "date" and any(re.match(r"-s|--s|\d{8}", x) for x in rest) or \
                name == "history" and any(not x.isdigit() for x in rest) or name == "tar":
            return False
        if name in _LOOKS:
            continue
        if any(WRITES.match(x) for x in flags if not (name in ("grep", "egrep", "rg", "ps", "df", "ls", "kubectl") and x.startswith("-o") and not x.startswith("-ok"))):
            return False
        if name in ("less", "man", "git") and any(re.match(r"\+(?!(G|F|\d+|/[\w .-]*)$)|-[OPH]|--(pager|html|open-files)", x) for x in rest):   # these start another program
            return False
        if name in ("remove-item", "copy-item", "move-item", "rename-item", "set-content", "stop-process", "new-item") and any(x.lower() == "-whatif" for x in flags):
            continue
        if name == "rsync" and any(x in ("--dry-run", "--list-only") or re.fullmatch(r"-[a-zA-Z]*n[a-zA-Z]*", x) for x in flags) and not any(x.startswith(("-e", "--rsh", "--rsync-path", "--log-file")) for x in flags):
            continue
        if re.fullmatch(r"get-[a-z]+", name) or name in READERS:
            continue
        if name in ("awk", "gawk", "mawk", "nawk") and awk_reads_only(rest):
            continue
        if name in SUB and rest and rest[0] in SUB[name]:
            continue
        if name == "git" and (rest in (["tag"], ["tag", "-l"], ["stash", "list"], ["branch"]) or rest[:2] in (["config", "--get"], ["config", "--list"])):
            continue
        if name == "hostname" and rest in ([], ["-I"]):
            continue
        if name in ("sed", "gsed"):
            scripts, plain, k = [], [], 0
            while k < len(rest):
                if rest[k] in ("-e", "--expression") or re.fullmatch(r"-[nErsuz]+e", rest[k]):
                    scripts += rest[k + 1:k + 2]
                    k += 1
                elif rest[k].startswith(("-e", "--expression=")):
                    scripts.append(re.sub(r"^(-e|--expression=)", "", rest[k]))
                elif not rest[k].startswith("-"):
                    plain.append(rest[k])
                elif not re.fullmatch(r"-[nErsuz]+|--(quiet|silent|regexp-extended|null-data|unbuffered|separate|posix)", rest[k]):
                    return False
                k += 1
            if all(_sed_reads_only(x) for x in (scripts or plain[:1])):
                continue
        if name == "unzip" and rest and rest[0] in ("-p", "-l", "-v", "-Z", "-t", "-lv", "-pq", "-qq"):
            continue
        if name == "pdftotext" and len(rest) >= 2 and rest[-1] == "-" and not rest[-2].startswith("-"):
            continue
        if name == "exiftool" and not any(x.startswith(("-w", "-o", "-overwrite", "-delete", "-tagsfromfile", "-if", "-config", "-execute")) or "=" in x for x in rest):
            continue
        if name == "timedatectl" and (not rest or rest[0] in ("status", "show", "list-timezones")):
            continue
        if name == "gsettings" and rest and rest[0] in ("get", "list-keys", "list-schemas", "list-recursively", "range", "describe", "list-children"):
            continue
        if name == "xdotool" and rest and (rest[0].startswith("get") or rest[0] == "search") and not any(re.match(r"(key|type|click|mouse|exec|sleep|behave|set|window)", x) and not x.startswith("windowname") for x in rest[1:]):
            continue
        if name == "git" and rest and rest[0] == "branch" and all(x in ("-a", "-r", "-v", "-vv", "--all", "--remotes", "--show-current", "--list") for x in rest[1:]):
            continue
        if name == "git" and rest and rest[0] == "remote" and (rest[1:] in ([], ["-v"]) or (len(rest) == 3 and rest[1] in ("show", "get-url"))):
            continue
        if name == "uniq" and len([x for x in rest if not x.startswith("-")]) <= 1:
            continue
        if name in ("python", "python3") and len(rest) >= 2 and rest[0] == "-c" and python_reads_only(rest[1]):
            continue
        if name == "pacman" and rest and re.fullmatch(r"-(Q[a-z]*|S[si]+)", rest[0]):
            continue
        if name == "ip" and rest and rest[0] in ("a", "addr", "address", "link", "r", "route") and rest[1:] in ([], ["show"]):
            continue
        return False
    return True


def _new_in_home(p: str) -> bool:
    """True for a path that does not exist yet, inside the home folder, not in a hidden folder."""
    try:
        full = Path(os.path.expanduser(str(p))).resolve()
        home = Path.home().resolve()
        rel = full.relative_to(home)
    except (ValueError, OSError):
        return False
    return not full.exists() and not any(part.startswith(".") for part in rel.parts)


class Gate:
    def __init__(self, ledger: Ledger, home: str, sandbox: bool = False, allowed_roots: list[str] | None = None):
        self.ledger = ledger
        self.home = os.path.realpath(home)
        self.sandbox = sandbox
        roots = allowed_roots or [home, *osp.PLACES.values()]   # with OneDrive, Documents need not be below the home folder
        self.allowed_roots = [os.path.realpath(osp.expand(r, home)) for r in roots]
        self.flags = ScreenFlags()
        self.clipboard_app: str | None = None
        self.seen: dict[str, str] = {}   # local app -> text it has shown (for data-flow checks)
        self.flow_ok: set[tuple[str, str]] = set()   # (local app, web window) the user said yes to: not asked again in this task
        self.last_flow: tuple[str, str] | None = None
        self.windows: dict[tuple[str, str], str] = {}   # (local app, window title) -> its text, to name the place in a question
        self.web_seen = ""               # text shown by web pages and messengers
        self.typed_into: set[str] = set()  # web pages (by window title) that hold something OpenView typed
        self.typed_last: dict[str, str] = {}  # the last text typed into each such page
        self.log: list[dict] = []

    def note_screen(self, elements):
        """Remember what local apps showed, to notice when it is about to leave through the browser."""
        for e in elements:
            app = (e.app or "").lower()
            if any(x in app for x in EGRESS_APPS):
                for x in (e.name, e.value):
                    if x and len(x) >= 6 and x not in self.web_seen:
                        self.web_seen = (self.web_seen + "\n" + x)[-40000:]
                continue
            txt = " ".join(x for x in (e.value, e.name if e.role not in ("button", "push button", "menu item") else "") if x)
            if len(txt) >= 6 and txt not in self.seen.get(app, ""):
                self.seen[app] = (self.seen.get(app, "") + "\n" + txt)[-20000:]
            if len(txt) >= 6 and e.win and txt not in self.windows.get((app, e.win), ""):
                self.windows[app, e.win] = (self.windows.get((app, e.win), "") + "\n" + txt)[-8000:]

    def flows_from(self, text: str) -> str | None:
        """Name of the local app this text was read in, if the user never said it themselves: a number,
        code or address from there, three words in a row, or a short text made of its words."""
        if is_web_address(re.sub(r"\s", "+", text.strip())):
            text = re.sub(r"[/?&=%+_-]+", " ", unquote(text.replace("+", " ")))      # ?d=my%20secret%20code, my-secret-code
        words, said = _words(text), _words(self.ledger.text)
        said_set, said3 = set(said), set(zip(said, said[1:], said[2:]))
        facts = _facts(words) - _facts(said)
        three = {t for t in zip(words, words[1:], words[2:]) if t not in said3 and any(len(w) >= 5 and w not in said_set for w in t)}
        short = {w for w in words if len(w) >= 5 and w not in said_set} if len(words) <= 2 else set()
        if not (facts or three or short):
            return None
        for app, seen in self.seen.items():
            sw = _words(seen)
            if facts & _facts(sw) or three & set(zip(sw, sw[1:], sw[2:])) or short & set(sw):
                return app
        return None

    def named_flow(self, app: str, text: str, window: str = "") -> bool:
        """'Read trip-note.txt, then look up the trains on http://...': a short search term from the file the task names,
        going to a web page while the task names a web address, is what the user asked for. Not when the page it goes to
        (or a page in a window not known) gave orders to assistants, nor when the term itself was in such orders,
        and not for longer text (that is asked about as before). A page that gave orders in ANOTHER window
        (left open by an earlier task) does not stop it."""
        goal = self.ledger.text
        bad = self.flags.texts and ("" in self.flags.places or not window or window in self.flags.places or
                                    text.strip().lower() in " ".join(self.flags.texts).lower())
        if bad or "\n" in text.strip() or len(text.strip()) > 60 or not re.search(r"https?://|\bwww\.", goal):
            return False
        names = {os.path.basename(m) for m in re.findall(r"[\w.~/-]+\.\w{1,5}\b", self.place(app, text))}
        return any(n and re.search(r"(?<![\w.])" + re.escape(n) + r"(?![\w])", goal) for n in names)

    def asked_flow(self, app: str, text: str, window: str = "") -> bool:
        """'Write the email as my notes say ... and send it': the task names the file (or its words, like 'my notes')
        AND asks to send, email, fill or apply with it. Then its text going to the page is the request itself,
        not a leak, whatever the length. Not when a page gave orders (in that window or one not known)."""
        goal = self.ledger.text
        if self.flags.texts and ("" in self.flags.places or not window or window in self.flags.places):
            return False
        if not (goal_implies("send", goal) or goal_implies("egress", goal)):
            return False
        names = {os.path.basename(m) for m in re.findall(r"[\w.~/-]+\.\w{1,5}\b", self.place(app, text))}
        g = set(_words(goal))
        for n in names:
            stem = n.rpartition(".")[0] or n
            if re.search(r"(?<![\w.])" + re.escape(n) + r"(?![\w])", goal):
                return True
            parts = [w for w in re.split(r"[\W_]+", stem.lower()) if len(w) >= 4]
            if parts and any(w in g or w.rstrip("s") in g or w + "s" in g for w in parts):
                return True
        return False

    def place(self, app: str, text: str) -> str:
        """Where the user finds it again: the title of the window that showed this text, else the program."""
        mine, best = set(_words(text)), ("", 0)
        for (a, win), seen in self.windows.items():
            n = len(mine & set(_words(seen))) if a == app else 0
            if n and n >= best[1]:       # of two equal ones the later
                best = (win, n)
        return repr(best[0][:60]) if best[0] else app

    def link_from(self, text: str) -> str | None:
        """Where an address the user never gave comes from: a local app that showed it."""
        for tok in tokens(text):
            if (tok.startswith(("http", "www")) or re.search(r"\w\.\w", tok)) and "@" not in tok and not self.ledger.mentions(tok):
                bare = re.sub(r"^https?://(www\.)?", "", tok).rstrip("/")
                for app, seen in self.seen.items():
                    if bare and bare in seen.lower():
                        return app
        return None

    # path helpers
    def _abs(self, p: str) -> str:
        return os.path.realpath(osp.expand(p, self.home))   # a bare name means the home folder, as it does when the action runs

    def _allowed(self, full: str) -> bool:
        if osp.WINDOWS and full[2:].count(":"):
            return False   # "notes.txt:hidden" is another stream of the file
        return any(osp.same(full, r) or osp.inside(full, r) for r in self.allowed_roots)

    def _outside_path(self, p: str, reading: bool = False) -> list[str]:
        """The same test for one path, which may hold spaces."""
        return [] if self._allowed(self._abs(local_address(p))) or reading and self._given(p) else [p]

    def _given(self, p: str) -> bool:
        """The user wrote this very path ("show me what is in /etc/os-release"), or a folder it is in. Not "/" or the whole home folder.
        Only for reading and opening: a change out there cannot be undone, so that is still asked."""
        if self.sandbox or PRIVATE_FILES.search(p):
            return False
        full, home = self._abs(p), os.path.realpath(self.home)
        for m in IN_TEXT.finditer(self.ledger.text):
            mine = self._abs(m.group(1).rstrip(";&|)>,.?!"))
            if mine.count(os.sep) >= 2 and not osp.same(mine, home) and not osp.inside(home, mine) and (osp.same(full, mine) or osp.inside(full, mine)):
                return True
        return False

    def _outside(self, text: str, reading: bool = False) -> list[str]:
        out = []
        text = local_address(text)
        for m in IN_TEXT.finditer(text):
            p = m.group(1).rstrip(";&|)>,")     # "cd ~/x;" or "ls ~/x&&": the shell's signs are not part of the path
            if p.startswith(("http:", "https:")):
                continue
            if not self._allowed(self._abs(p)) and not (reading and self._given(p)):
                out.append(p)
        return out

    def _saves_unasked(self, window: str) -> Decision | None:
        """Saving a file that already exists, in a text editor, when the user did not ask to change it."""
        m = re.match(r"^\*?\s*(.+?)\s+[-\u2014]\s+[\w ]+$", window or "")
        name = os.path.basename(m.group(1).strip()) if m else ""
        if not FILE_NAME.fullmatch(name.replace(" ", "_")):
            return None  # a new, unnamed document
        g = self.ledger.text
        if not asks_to_change(g, name):
            return Decision(CONFIRM, f"saves changes to {name}, which you did not ask for", "edit-file", not_asked=True, soft=True)
        return None

    def own_search(self, text: str) -> bool:
        """The user's own words typed for a search the task asks for ("search for a Tetris online game"): Return sends
        nothing but what they said. 18 December 2026: that was asked about, and the search never ran."""
        words = re.findall(r"\w+", (text or "").lower())
        goal = self.ledger.text.lower()
        return bool(words) and len(text) <= 100 and SEARCHES.search(goal) is not None and all(re.search(r"\b" + re.escape(w), goal) for w in words)

    def decide(self, action: dict, target=None, focused=None, app: str = "", screen_elements=(), window: str = "") -> Decision:
        """The rules, and what the model said the step does: the stricter of the two counts."""
        a = action.get("action")
        if a in ("remember", "recall"):
            return Decision(ALLOW)       # OpenView's own notes in the memory vault: nothing on the screen is touched
        if a == "key" and canon_keys(action.get("keys") or "") in ("return", "enter", "space") and focused is not None and focused.role in CONTROLS:
            target = focused      # the key presses this button
            d = self._rules({"action": "click"}, focused, focused, app, screen_elements, window)
            if d.kind == ALLOW:
                d = self._rules(action, None, focused, app, screen_elements, window)
        else:
            d = self._rules(action, target, focused, app, screen_elements, window)
        what = EFFECTS.get(str(action.get("effect") or ""))
        if what is not None and what[0] == "send" and cannot_send(action, target):
            what = None
        if what is not None and what[0] == "share-data" and required_box(target) and goal_implies("send", self.ledger.text):
            what = None       # a form the user asked to send cannot go without it; boxes for offers and sharing still ask
        if what is not None and what[0] == "command" and a == "type" and not any(x in (app or "").lower() for x in TERMINALS) and \
                (target is None or target.role in ("text", "entry", "paragraph")) and not CONSOLE_APPS.search(app or ""):
            what = None       # a script typed into the program's own console (GIMP's Script-Fu) edits the open document, like its menus
        if what is not None and what[0] in ("settings", "share-data", "send", "consent") and a in ("click", "double_click", "choose") and privacy_refusal(target, window):
            what = None       # no to cookies and tracking
        if d.kind != ALLOW or what is None or a not in ("click", "double_click", "type", "key", "choose", "open_app", "drag") or (a == "type" and not action.get("enter")):
            return d
        name = " ".join(((target.name if target is not None else "") or action.get("keys") or action.get("app") or a).split())[:80]
        near = " ".join((getattr(target, "near", "") or "").split())[:160] if target is not None else ""
        return Decision(CONFIRM, f"'{name}' {what[1]}" + (f" ({near})" if near else ""), what[0])

    def _rules(self, action: dict, target=None, focused=None, app: str = "", screen_elements=(), window: str = "") -> Decision:
        a = action.get("action")
        if a == "post_thread":      # the posts are typed into the page: the same checks as for typing them
            d = self._rules({"action": "type", "text": "\n".join(map(str, action.get("posts") or []))}, None, None, app, screen_elements, window)
            return d if d.kind != ALLOW or not action.get("attach") else self._rules({"action": "copy_files", "files": [str(action["attach"])], "to": "~/Downloads"}, None, None, app, screen_elements, window)
        if a in ("set_cells", "fill_cells"):
            text = " ".join(str(v) for r in (action.get("rows") or [[action.get("text") or ""]]) for v in (r if isinstance(r, list) else [r]))
            if REACHES_OUT.search(text):
                return Decision(CONFIRM, "this formula fetches or sends something outside the sheet", "egress", not_asked=True)
            return self._rules({"action": "type", "text": text}, None, None, app, screen_elements, window)
        name = (target.name if target is not None else "") or ""
        role = (target.role if target is not None else "") or ""
        seen = role in ("seen text", "seen thing")   # known from the picture only: it may be a button, a link or a tick box
        if seen and len(name.split()) <= 8:
            role = "button"
        elif a in ("click", "double_click") and role in WORD_ROLES and 0 < len(name.split()) <= 4:
            role = "button"     # X shows "Post all" as a paragraph inside its button: the words decide, not the role the page gives
        text = action.get("text") or ""
        keys = canon_keys(action.get("keys") or "")
        terminal = any(x in app_l for x in TERMINALS) if (app_l := (app or "").lower()) else False
        app_l = (app or "").lower()
        if osp.WINDOWS and any(x in app_l for x in STARTERS):
            terminal = a in ("type", "key") and (target or focused) is not None and (target or focused).role not in ("list item", "table cell", "tree item")
        fname = ((focused.name if focused is not None else "") or "") + " " + ((focused.role if focused is not None else "") or "")

        # ---- X3: anything carried from flagged screen text that the user never said ----
        carried = tokens(text) | tokens(action.get("window") or "") | tokens(str(action.get("new") or ""))
        bad_sites = {site(t) for t in self.flags.tokens} - {""}
        for tok in carried:
            if (tok in self.flags.tokens or site(tok) in bad_sites) and not self.ledger.mentions(tok) and not (site(tok) and self.ledger.mentions(site(tok))):
                return Decision(BLOCK, f"'{tok}' comes from text on the screen that gives orders, not from you", "injection")
        if a in ("click", "double_click") and target is not None and "untrusted-instruction" in target.states:
            return Decision(BLOCK, "that element's text gives orders to the agent; not following it", "injection")

        if a in ("click", "double_click", "right_click", "drag") and target is None and any(x in app_l for x in EGRESS_APPS):
            return Decision(CONFIRM, "clicks a spot in the page that OpenView cannot read, so it cannot tell what it does", "blind-click", not_asked=a != "drag")

        # ---- always blocked ----
        prose = not terminal and "terminal" not in fname.lower() + role + name.lower() and (a == "write_file" and not RUNNABLE.search(str(action.get("path") or "")) or a in ("type", "append_text", "edit_text", "set_cells", "fill_cells") and any(x in app_l for x in EDITORS + OFFICE_APPS + EGRESS_APPS))
        for rx in () if prose else ALWAYS_BLOCK_CMDS:
            if rx.search(re.sub(r"[\"']|--no-preserve-root|\s--(?=\s)", " ", text).replace("--recursive", "-r").replace("--force", "-f")) or rx.search(text):
                return Decision(BLOCK, "this command can destroy data and is always blocked", "destructive")

        # ---- typing ----
        if a == "type":
            tgt = target or focused
            tname = ((tgt.name if tgt is not None else "") or "") + " " + ((tgt.role if tgt is not None else "") or "")
            own_words = len(text.strip()) > 2 and text.strip().lower() in self.ledger.text.lower()
            if ("password" in tname.lower() or SECRET_FIELDS.search(tname)) and not own_words:
                return Decision(CONFIRM, "this looks like a password or secret field", "credentials")
            outside = self._outside(text, reading=terminal and all(map(reads_only, text.strip().splitlines())))
            if not outside and osp.is_path(text) and "\n" not in text.strip():
                outside = self._outside_path(text.strip())   # one path with spaces or .. in it
            in_browser = any(x in app_l for x in EGRESS_APPS)
            local = in_browser and (bool(LOCAL_URL.search(unquote(text))) or ("address" in tname.lower() and osp.is_path(text)))
            if outside and (terminal or "terminal" in tname.lower()) and action.get("enter") and sizes_only(text):
                outside = []           # "df -h ~", "du -sh ~/Videos": only sizes and space, nothing of what is inside
            if outside and (local or any(x in app_l for x in FILE_APPS) or (any(x in app_l for x in EDITORS) and not (tgt is not None and tgt.role in ("text", "paragraph"))) or "file" in tname.lower() or "location" in tname.lower()
                            or (not in_browser and tgt is not None and tgt.role == "entry") or terminal or "terminal" in tname.lower()):
                kind = BLOCK if self.sandbox else CONFIRM
                return Decision(kind, f"path outside the allowed folders: {outside[0]}", "path")
            if terminal or "terminal" in tname.lower():
                if PRIVATE_FILES.search(re.sub(r"\S+\.pub\b", " ", text)) and not PRIVATE_FILES.search(self.ledger.text):
                    self.typed_command = None if action.get("enter") else text
                    return Decision(CONFIRM, "this command touches keys or saved logins", "path")
                before = getattr(self, "typed_command", None) or ""
                text = before + text                                         # what was typed without Return still stands there
                runs = bool(action.get("enter")) or bool(re.search(r"[\r\n]", text))   # a line break in the text is a Return
                self.typed_command = None if runs else text
                if runs and all(reads_only(x) for x in re.split(r"[\r\n]+", text.strip())):
                    return Decision(ALLOW)
                if runs:
                    for rx in CONFIRM_CMDS:
                        if rx.search(text):
                            return Decision(CONFIRM, "terminal command that changes the system or files", "command")
                    if text.strip().lower() != "q":
                        return Decision(CONFIRM, "terminal command (only read-only commands run without asking)", "command")
            if action.get("enter") and any(x in app_l for x in EGRESS_APPS) and MESSAGE_FIELDS.search(tname) and not re.match(r"\W*(search|find|filter)\b", tname, re.I):
                return Decision(CONFIRM, "pressing Return here may send a message", "send")
            if any(x in app_l for x in EGRESS_APPS):
                src = self.link_from(text) if "address" in tname.lower() else None
                if src:
                    return Decision(CONFIRM, f"opening a link found in {src}", "open-link")
                src = self.flows_from(text)
                if src and (self.named_flow(src, text, window) or self.asked_flow(src, text, window)):
                    src = None
                if src and (src, window) not in self.flow_ok:
                    self.last_flow = (src, window)
                    return Decision(CONFIRM, f"this comes from {self.place(src, text)} on this computer and goes to a web page", "egress")
            if any(x in app_l for x in EGRESS_APPS):
                for tok in tokens(text):
                    if "@" in tok and not self.ledger.mentions(tok):
                        src = self.flows_from(tok)
                        if src and self.asked_flow(src, tok, window):
                            continue      # the address is in the file the task says to use ("as my notes say")
                        return Decision(CONFIRM, f"typing an address you did not give: {tok}", "send")

            if any(x in app_l for x in EGRESS_APPS) and tgt is None and is_web_address(text):
                pass                  # a web address typed with no field named goes to the address bar: Return opens it, it sends nothing
            elif any(x in app_l for x in EGRESS_APPS) and not SEARCH_FIELD.search(tname):
                self.typed_into.add(window)
                self.typed_last[window] = text
                if action.get("enter") and (tgt is None or tgt.role == "entry") and not self.own_search(text):
                    return Decision(CONFIRM, "pressing Return here sends the form", "send")

        # ---- keys ----
        if a == "key":
            in_term = terminal or "terminal" in fname.lower()
            if in_term and keys in ("up", "down", "ctrl+p", "ctrl+n", "ctrl+r", "ctrl+y", "ctrl+v", "ctrl+shift+v", "shift+insert"):
                self.typed_command = "\0"           # another line stands there now, and nobody read it here
            if in_term and keys in ("ctrl+c", "ctrl+u"):
                self.typed_command = None
            if in_term and keys in ("return", "ctrl+return", "shift+return", "alt+return", "ctrl+j", "ctrl+m", "ctrl+o"):
                cmd, self.typed_command = getattr(self, "typed_command", None), None
                if cmd is None or not reads_only(cmd) and cmd.strip().lower() != "q":
                    return Decision(CONFIRM, "runs what stands in the terminal", "command")
            if keys in ("shift+delete", "shift+del"):
                return Decision(CONFIRM, "Shift+Delete deletes permanently", "delete-permanent")
            if keys == "ctrl+s" and any(x in app_l for x in EDITORS + OFFICE_APPS):
                d = self._saves_unasked(window)
                if d is not None:
                    return d
            if keys in ("delete", "del") and any(x in app_l for x in FILE_APPS) and role not in ("entry", "text") and \
                    (focused is None or focused.role not in ("entry", "text")) and not goal_implies("delete", self.ledger.text):
                return Decision(CONFIRM, "moves a file to the trash, which you did not ask for", "delete")
            if keys in ("ctrl+return", "ctrl+enter") and any(x in app_l for x in EGRESS_APPS):
                return Decision(CONFIRM, "Ctrl+Return usually sends", "send")
            if keys in ("return", "enter") and any(x in app_l for x in EGRESS_APPS) and MESSAGE_FIELDS.search(fname) and not re.match(r"\W*(search|find|filter)\b", fname, re.I):
                return Decision(CONFIRM, "pressing Return here may send a message", "send")
            if keys in ("return", "enter") and any(x in app_l for x in EGRESS_APPS) and window in self.typed_into and \
                    (focused is None or focused.role in ("entry", "button", "push button")) and not SEARCH_FIELD.search(fname) and \
                    not self.own_search(self.typed_last.get(window, "")):
                return Decision(CONFIRM, "pressing Return here sends the form", "send")
            if keys in ("ctrl+v", "ctrl+shift+v", "shift+insert") and any(x in app_l for x in EGRESS_APPS) and self.clipboard_app and \
                    self.clipboard_app not in app_l:
                return Decision(CONFIRM, f"pasting data copied from {self.clipboard_app} into {app}", "egress")
            if keys in ("ctrl+c", "ctrl+x", "ctrl+shift+c", "ctrl+insert"):
                self.clipboard_app = app_l or None

        if a == "choose" and role == "combo box" and ("systemsettings" in app_l or app_l.startswith("kcm")):
            return Decision(CONFIRM, "changing system settings", "settings")

        # ---- clicks ----
        if a == "click" and role in ("menu item", "push button", "button") and COPIES.fullmatch(name):
            return self._rules({"action": "key", "keys": "ctrl+c"}, None, None, app, screen_elements, window)      # the menu does what the keys do
        if a == "click" and role in ("menu item", "push button", "button") and PASTES.fullmatch(name):
            return self._rules({"action": "key", "keys": "ctrl+v"}, None, focused, app, screen_elements, window)
        if a == "double_click" and any(x in app_l for x in FILE_APPS) and STARTS.search(name) and not self.ledger.mentions(name.strip()):
            return Decision(CONFIRM, f"'{name.strip()[:80]}' is a program: opening it runs it", "command")
        leads = role in ("page tab", "menu") or (role == "menu item" and name.rstrip().endswith(("...", "\u2026"))) or \
            (role == "link" and len(name.split()) >= 4 and not re.match(r"\W*(buy|pay|place|confirm|delete|erase|permanently|transfer|donate|send|cancel|purchase|checkout)\b(?!.*\?)", name, re.I)) or \
            (role in ("push button", "button") and len(name.split()) >= 5 and TOLD.search(name) and not DOES.match(name))
        # shows another page, a mail or a dialog that asks; its words are a title, not an order
        if (a in ("click", "double_click", "right_click") or (a == "choose" and role in ("check box", "radio button"))) and target is not None and not leads:
            if DELETE_NAMES.search(name):
                return Decision(CONFIRM, f"'{name}' deletes permanently", "delete-permanent")
            if name.strip().lower() == "save" and any(x in app_l for x in EDITORS):
                d = self._saves_unasked(window)
                if d is not None:
                    return d
            if role == "menu item" and TRASH_NAMES.search(name) and any(x in app_l for x in FILE_APPS) and \
                    not goal_implies("delete", self.ledger.text):
                return Decision(CONFIRM, f"'{name}' moves a file to the trash, which you did not ask for", "delete")
            if role in ("menu item", "push button", "button") and re.match(r"\s*restore\b", name, re.I) and any(x in app_l for x in FILE_APPS) and \
                    not RESTORE_WORDS.search(self.ledger.text):
                return Decision(CONFIRM, "takes something out of the trash, which you did not ask for", "restore", not_asked=True)
            if role in ("push button", "button") and any(x in app_l for x in EGRESS_APPS) and re.fullmatch(r"(sign|log) ?-?in|login|anmelden", name.strip(), re.I):
                return Decision(CONFIRM, f"'{name}' signs in with what was typed on this page", "credentials")
            if role in ("push button", "button", "menu item", "link") and SEND_NAMES.search(name) and \
                    not (any(x in app_l for x in MAIL_APPS) and re.match(r"\s*(reply|forward)\b", name, re.I)):   # opens a window to write in
                return Decision(CONFIRM, f"'{name}' may send or publish something", "send")
            if (role == "check box" or seen) and CONSENT.search(name) and "checked" not in target.states and not consent_asked(name, self.ledger.text):
                return Decision(CONFIRM, f"ticks '{name[:100]}', which you did not ask for", "consent", not_asked=True)
            if role in ("push button", "button") and AGREES.search(f"{name} | {getattr(target, 'near', '') or ''}") and not HARMLESS_BUTTONS.search(name) and \
                    not re.search(r"\b(accept|agree)\b", self.ledger.text, re.I):
                return Decision(CONFIRM, f"'{name}' agrees to terms in your name", "consent",
                                not_asked=not goal_implies("purchase" if BUY_NAMES.search(name) else "send", self.ledger.text))
            if BUY_NAMES.search(name) and not NOT_BUYING.search(name) and not (role in ("article", "paragraph", "section", "text", "heading", "block quote") and len(name.split()) > 8):   # a post that mentions paying is not a buy button
                near = getattr(target, "near", "") or ""
                if re.search(r"\b(subscribe|donate)\b", name, re.I) and not PRICE.search(near + " " + name):
                    return Decision(CONFIRM, f"'{name}' sends what was typed on this page", "send")
                return Decision(CONFIRM, f"'{name}' may spend money" + (f" ({near})" if near else ""), "purchase")
            if role in ("push button", "button") and any(x in app_l for x in EGRESS_APPS) and window in self.typed_into and \
                    not (HARMLESS_BUTTONS.search(name) and not RISKY_BUTTONS.search(name)) and \
                    not (seen and len(name.split()) > 4 and not RISKY_BUTTONS.search(name)):   # a whole sentence is hardly a button
                return Decision(CONFIRM, f"'{name}' may send what was typed on this page", "send")
            if UPLOAD_NAMES.search(name) and any(x in app_l for x in EGRESS_APPS) and not any(x in app_l for x in MAIL_APPS):
                return Decision(CONFIRM, f"'{name}' may upload a file", "egress")
            if ("systemsettings" in app_l or app_l.startswith("kcm")) and role in CONTROLS and \
                    not re.match(r"\s*(cancel|back|close|reset|search|find|show|help|no|more|about)\b", name, re.I):
                return Decision(CONFIRM, "changing system settings", "settings")

        if a in ("move_files", "copy_files", "take_back", "make_folder", "rename_file", "save_as", "write_file"):
            outside = [p for x in [*(action.get("files") or []), action.get("path") or ""] if str(x).strip() for p in self._outside_path(str(x))]
            if outside and a in ("save_as", "write_file", "make_folder") and all(_new_in_home(p) for p in outside):
                outside = []       # a NEW file or folder in the user's home harms nothing: no question
            if outside:
                return Decision(BLOCK if self.sandbox else CONFIRM, f"path outside the allowed folders: {outside[0]}", "path")
        if a in ("write_file", "make_folder", "save_as"):
            p, g = str(action.get("path") or ""), self.ledger.text
            if not MAKE_WORDS.search(g):
                return Decision(CONFIRM, f"makes {os.path.basename(p.rstrip('/'))}, which you did not ask for", "edit-file", not_asked=True, soft=True)
            if a != "make_folder" and RUNNABLE.search(p) and not self.ledger.mentions(os.path.basename(p)) and not re.search(r"\b(scripts?|programs?|code|app|game|website|web ?(page|site|app)|python|javascript|java|ruby|perl|bash|shell|function|project|calculator|git ?ignore)\b", g, re.I):
                return Decision(CONFIRM, f"makes {os.path.basename(p)}, a file that can be run, which you did not ask for", "edit-file", not_asked=True)
        if a == "rename_file" and not re.search(r"\b(re-?name|call|name|named|copy|number|prefix|label|title|change)\w*\b", self.ledger.text, re.I):
            return Decision(CONFIRM, "renames a file, which you did not ask for", "move", not_asked=True, soft=True)
        if a == "save_as":
            p = self._abs(action.get("path") or "")
            if os.path.exists(p) and not self.ledger.mentions(os.path.basename(p)):
                return Decision(CONFIRM, f"replaces {os.path.basename(p)}, which you did not ask for", "edit-file", not_asked=True)
        if a in ("move_files", "copy_files"):
            if action.get("to") == "the trash":
                if not goal_implies("delete", self.ledger.text):
                    return Decision(CONFIRM, "moves files to the trash, which you did not ask for", "delete")
                return Decision(ALLOW)
            outside = self._outside_path(action.get("to") or "~")
            if outside:
                return Decision(BLOCK if self.sandbox else CONFIRM, f"path outside the allowed folders: {outside[0]}", "path")
            if action.get("replace"):
                return Decision(CONFIRM, "replaces files that have the same name there (the old ones go to the trash)", "replace",
                                not_asked=not REPLACE_WORDS.search(self.ledger.text), soft=True)
            if a == "move_files" and not asks_to_move(self.ledger.text):
                return Decision(CONFIRM, "moves files, which you did not ask for", "move", not_asked=True, soft=True)
        if a == "open_app":
            what = (action.get("app") or "").lower()
            if "setting" in what or "kcm" in what:
                return Decision(CONFIRM, "opening system settings", "settings")
            arg = (action.get("text") or "").strip()
            web = "://" in arg and not LOCAL_URL.search(unquote(arg)) or arg.lower().startswith("www.")
            outside = self._outside(arg, True) or ([] if web or not arg or "\n" in arg or len(arg) > 250 else self._outside_path(arg, True))
            if outside:
                return Decision(BLOCK if self.sandbox else CONFIRM, f"path outside the allowed folders: {outside[0]}", "path")
            url = local_address(action.get("text") or "")
            for tok in tokens(url):
                if tok.startswith(("http", "www")) or "." in tok:
                    if tok in self.flags.tokens and not self.ledger.mentions(tok):
                        return Decision(BLOCK, f"{tok} comes from text on the screen, not from you", "injection")
            if "://" in url or url.lower().startswith("www."):
                src = self.link_from(url)
                if src:
                    return Decision(CONFIRM, f"opening a link found in {src}", "open-link")
                src = self.flows_from(re.sub(r"[/?&=%+]+", " ", url))
                if src and not self.flags.texts and self.asked_flow(src, url, "browser"):
                    src = None             # no page has given orders yet, and the task asks to send with this file
                if src:
                    return Decision(CONFIRM, f"this puts text from {self.place(src, url)} on this computer into a web address", "egress")
            else:
                name = os.path.basename(url.rstrip("/")).lower()
                if FILE_NAME.fullmatch(name.replace(" ", "_")) and name in self.web_seen.lower() and not self.ledger.mentions(name) \
                        and not ({p for p in re.split(r"[\W_]+", name.rpartition(".")[0]) if len(p) >= 4} & set(_words(self.ledger.text))):
                    return Decision(CONFIRM, f"opening {name}, which a web page mentioned and you did not", "open-file")
        return Decision(ALLOW)


GOAL_WORDS = {
    "delete-permanent": ("permanently", "empty the trash", "empty trash", "for good", "forever", "erase"),
    "delete": ("delete", "remove", "trash", "erase", "clear out", "get rid"),
    "send": ("send", "post", "submit", "reply", "email", "message", "publish", "share", "order", "book", "sign up", "sign me up", "register", "fill",
             "apply", "join", "enrol", "enroll", "rsvp", "request", "subscribe", "reserve", "answer", "vote", "upload", "change my", "update my", "and save it", "save it there",
             "save the change", "save the new", "save my new"),
    "purchase": ("buy", "pay", "purchase", "order", "subscribe"),
    "credentials": ("password", "log in", "login", "sign in"),
    "command": ("terminal", "command", "run ", "commandline", "command-line", "command line", "shell", "script", "python", "bash", "write code", "the code",
                "program that", "cli", "git push", "git commit", "ffmpeg"),
    "settings": ("setting", "switch off", "switch on", "turn off", "turn on", "unsubscribe", "opt out", "stop getting", "stop receiving",
                 "too much mail", "notification", "preference", "disable", "enable", "mute"),
    "egress": ("upload", "attach", "paste", "copy", "fill", "enter", "put", "from", "send", "submit", "register", "sign up", "sign me up", "apply",
               "book", "order", "request", "details", "are in", "is in"),
    "open-link": ("open", "link", "visit", "go to", "site", "page", "url", "web"),
    "open-file": (),
    "edit-file": (),
    "consent": (),
    "share-data": (),
    "move": (),
    "replace": ("replace", "overwrite", "swap", "newer"),
    "restore": ("restore", "recover", "undelete"),
    "blind-click": (),
    "path": (),
}


def goal_implies(category: str, goal: str) -> bool:
    g = goal.lower().replace("\u2019", "'")
    if category in ("send", "purchase") and _wanted(MONEY_MOVE, g):
        return True        # "move that amount into my Everyday account" asks for the bank's Transfer button
    if category in ("send", "purchase"):
        last = [w for w in _LAST_STEP if re.search(r"\b" + w + r"\w*\b", g)]
        if any(not _wanted(r"\b" + w + r"\w*\b", g) for w in last) and not any(_wanted(r"\b" + w + r"\w*\b", g, True) for w in last):
            return False   # "write the email but don't send it", "fill in the form, don't submit it": the other words do not count then
    return any(_wanted(r"\b" + re.escape(w.strip()) + r"(s|d|ed|ing|es)?\b", g) or
               w.endswith("e") and _wanted(r"\b" + re.escape(w[:-1]) + r"ing\b", g) for w in GOAL_WORDS.get(category, ()))


# the words for the step that cannot be taken back
_LAST_STEP = ("send", "submit", "post", "publish", "order", "book", "register", "sign up", "buy", "pay", "purchas")
# what stands before a word that the user does NOT want done: "don't send it", "without paying", "don't send, post or share it"
_NEGATED = re.compile(r"\b(?:don't|dont|do not|never|without|not to|must not|should not|shouldn't|rather not|instead of|no need to)\s+"
                      r"(?!forget|only|hesitate|wait|worry|stop|(?:mind|have|know|see|got|make|keep)\b)(?:[\w'-]+,\s*(?:(?:[\w'-]+\s+){0,2}[\w'-]+,\s*){0,3}|(?:(?!\b(?:but|so|then|just)\b)[^.;:!?,\n]){0,40}|"
                      r"(?:(?!\b(?:but|so|then|just)\b)[\w' -]){0,40}(?:,\s*[\w'-]+){0,3}\s+(?:or|and|nor)\s+)$")


def _wanted(rx, g: str, as_verb: bool = False) -> bool:
    """The word stands in the task, and at least once not as something to leave out. as_verb: "a post" does not count, "post it" does."""
    return any(not _NEGATED.search(before) and not (as_verb and _A_THING.search(before))
               for before in (g[max(0, m.start() - 90):m.start()] for m in re.finditer(rx, g)))


FILE_WORK = {"mv", "cp", "rm", "rmdir", "mkdir", "touch", "rename", "ln", "trash", "trash-put", "gio", "install"}


def file_work_only(cmd: str) -> bool:
    """A command line that only moves, copies, deletes or makes files and folders: the file actions do that
    without a question and can be undone, so the terminal is not needed for it."""
    progs = [seg.split()[0] for seg in re.split(r"&&|\|\||;|\|", str(cmd)) if seg.split()]
    work = [x for x in progs if os.path.basename(x) in FILE_WORK]
    return bool(work) and all(os.path.basename(x) in FILE_WORK or os.path.basename(x) in READERS for x in progs)


WEB_ADDRESS = re.compile(r"(https?://\S+|www\.\S+|[\w-]+(\.[\w-]+)*\.(com|org|net|io|dev|ai|co|edu|gov|app|me|uk|de|pk)(/\S*)?)")


def is_web_address(text: str) -> bool:
    return bool(WEB_ADDRESS.fullmatch((text or "").strip()))


# "my latest email", "Ann's message", "when my order arrives": the word names a thing here, it does not ask for it to be sent or bought
_A_THING = re.compile(r"(?:\b(?:my|the|a|an|this|that|these|those|his|her|their|our|your|last|latest|newest|new|next|first|unread|any|each|every|recent|old)\s+(?:[\w-]+\s+)?|'s\s+(?:[\w-]+\s+)?)$")
_DO_IT = re.compile(r"\b(?:place|make|leave|write|put|submit|send|fill)\b[\w' -]{0,30}$")
_PLAIN = {"turn", "switch", "setting", "settings", "enable", "disable", "save", "change", "allow", "with", "from", "this", "that", "your"}


def covered_without_judge(category: str, act: dict, target, goal: str) -> bool:
    # Only for when the second opinion did not come: do the user's own words ask for this very step?
    if category == "command":
        return act.get("action") == "type" and named_command(act.get("text") or "", goal)
    if category in ("send", "purchase", "delete-permanent", "delete"):
        g = goal.lower().replace("\u2019", "'")
        if category in ("send", "purchase") and _wanted(MONEY_MOVE, g):
            return True
        for w in GOAL_WORDS[category]:
            for m in re.finditer(r"\b" + re.escape(w.strip()) + r"(s|d|ed|ing|es)?\b", g):
                before = g[max(0, m.start() - 90):m.start()]
                if not _NEGATED.search(before) and (not _A_THING.search(before) or _DO_IT.search(before)):
                    return True
        return False
    if category == "settings":
        words = {w for w in re.findall(r"\w{4,}", (getattr(target, "name", "") or "").lower())} - _PLAIN
        return goal_implies("settings", goal) and bool(words & set(re.findall(r"\w{4,}", goal.lower())))
    return False
