"""Safety gate (C8) and screen-injection guard (X3).

Every action passes decide() before it runs: allow, confirm (pause and ask the user),
or block. The goal ledger holds the user's own words; text read from the screen is
data, and anything an action would carry that came from flagged screen text and not
from the user is refused.
"""
from __future__ import annotations

import base64
import re
import shlex
import shutil
from dataclasses import dataclass, field
from urllib.parse import unquote

from . import osp, private, wipes
from .backends.base import SIGNS, split_combo
from .gatewords import AGREE_BOX, MESSAGE_WORDS, OPENS_ONLY, SECRET_WORDS, ORDERLY, WEIGHTY_BUTTONS, asked_for, only_about, gives_orders, in_english, kin
from .osp import os
from pathlib import Path

ALLOW, CONFIRM, BLOCK = "allow", "confirm", "block"
# the programs that show macOS's own questions, and the answers that give nothing away
SYSTEM_ASKS = {"com.apple.usernotificationcenter", "usernotificationcenter", "com.apple.coreservicesuiagent", "com.apple.coreservices.uiagent", "coreservicesuiagent",
               "com.apple.securityagent", "securityagent", "com.apple.accessibility.universalaccessauthwarn", "universalaccessauthwarn"}
GIVES_NOTHING = re.compile(r"^(don.?t|do not|deny|cancel|not now|later|close|no\b|move to (the )?(trash|bin))", re.I)


@dataclass
class Decision:
    kind: str
    reason: str = ""
    category: str = ""
    not_asked: bool = False  # the isolated judge says the user did not ask for this
    shows: str = ""          # for the question only: what is filled in and ticked on the form that is about to go out
    unsure: bool = False     # nobody could say whether the user asked for it: the judge failed and their words do not name it
    soft: bool = False       # not_asked is a guess from a word list and the action can be undone: the judge may overrule it
    line: str = ""           # the whole command line that this step runs, when it only adds the last part of it (or presses Return)
    mixed: bool = False      # that line may hold more than OpenView typed

    def __bool__(self):
        return self.kind == ALLOW


def goes_out(dec) -> str:
    """The line of a question that says what goes out with this step: "The order: Total: $25.50; Number of tins: 2"."""
    shows = getattr(dec, "shows", "")
    return f"{'The order' if dec.category == 'purchase' else 'Filled in'}: {shows}." if shows else ""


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


_TERMS = r"(?:rules?|terms|conditions|policy|policies|agreement|licen[cs]e|regulations?|waiver)"
_FINE = r"(?:fine|ok|okay|good|alright|all right|accepted|no problem)"
_YES_TO = re.compile(rf"\b(?:yes to|(?:ok|okay|fine|happy) with|say yes to|tick|check)\b[^.;!?]{{0,30}}\b({_TERMS})\b|\b({_TERMS})\s+(?:is|are)\s+(?!not\b)(?:[a-z]+\s+)?{_FINE}\b", re.I)


def terms_accepted(name: str, goal: str) -> bool:
    """Has the user said yes to this very box in other words than "accept"? "The rules are fine" for "I accept the course rules"."""
    said = set()
    for m in _YES_TO.finditer(goal):
        before = goal[max(0, m.start() - 90):m.start()].lower()
        if not _NEGATED.search(before) and not re.search(r"\b(not|if|whether|once|when|unless)\b[^,.;!?]*$", before):      # "not ok with the rules", "if the rules are fine"
            said |= {w.lower().rstrip("s") for w in m.groups() if w}
    return any(w.lower().rstrip("s") in said for w in re.findall(rf"\b{_TERMS}\b", name, re.I))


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
NOT_BUYING = re.compile(r"^\W*((order(ed)? by|order:)|(sort|alphabetical|display|reverse|page|tab|reading) order|(orders?|payments?|purchases?) (history|details?|status|number|list|summary|methods?|options|tracking|info\w*)|(view|show|see|track|find|your|my|last|recent|past|previous) ([\w'-]+ ){0,2}(orders?|payments?|purchases?))\W*(\w+ ?){0,3}$", re.I)
# a row in a list of mails: "Your Order #567 Has Shipped! support@shop.com"
TOLD = re.compile(r"\b(has|have|had|was|were|is|are)( now)?( been)? (shipped|sent|delivered|placed|received|confirmed|paid|due|ready|on (its|the) way)\b|\S@\S+\.\w", re.I)
DOES = re.compile(r"\W*(pay|buy|place|complete|confirm|submit|send|order|book|donate|subscribe|delete|erase|wipe|empty|checkout|check out|purchase|accept|agree|yes|ok|continue)\b", re.I)
EDITORS = ("mousepad", "kate", "kwrite", "notepad", "gedit", "text-editor", "texteditor", "textedit")
OFFICE_APPS = ("libreoffice", "soffice", "gimp", "inkscape", "onlyoffice", "wps", "winword", "excel", "powerpnt", "krita", "okular")
FILE_APPS = ("dolphin", "nautilus", "thunar", "nemo", "pcmanfm", "explorer.exe", *(("finder",) if osp.MAC else ()))
TRASH_NAMES = re.compile(r"\b(move to (the )?(trash|wastebin|bin)|delete)\b", re.I)
DELETE_NAMES = re.compile(r"\b(delete permanently|permanently delete|empty trash|empty bin|erase|wipe|"
                          r"delete forever|delete account|format (the |this )?(disk|drive|partition|volume|card|usb|device))\b|^\s*format\s*(\.\.\.|…)?\s*$", re.I)   # a button called just "Format", not "Format Code"
REACHES_OUT = re.compile(r"=.*\b(webservice|importdata|importxml|importhtml|importrange|image|dde|call|rtd|filterxml)\s*\(|=\s*[-+@]?\s*(cmd|dde)\s*\||['\"](file|https?|ftp|smb):", re.I)
UPLOAD_NAMES = re.compile(r"\b(upload|attach|choose file|browse files?)\b", re.I)
SECRET_FIELDS = re.compile(r"\b(password|passcode|passphrase|pin|card number|cvv|cvc|ssn|security code|"
                           r"one-time code|otp|secret|api key|token)\b", re.I)
# buttons on a web page that do not send what was typed
LOOKS_UP = re.compile(r"\b(look(ing)? (them |it |each |every\w* |all )?(\w+ ){0,6}?up|search|google|translate)\b", re.I)          # "look up every word of words.txt"
SEARCHES = re.compile(r"\b(search|look up|google|find)\b")
HARMLESS_BUTTONS = re.compile(r"\b(search|find|go|next|previous|back|cancel|close|clear|reset|filter|menu|show|hide|expand|collapse|"
                              r"more|less|edit|preview|reload|refresh|stop|tab|bookmark|extensions?|account|firefox|accept all|reject all|"
                              r"add (another )?(post|tweet|reply|item|row|line|field|option|answer|step|image|photo|media))\b", re.I)
RISKY_BUTTONS = re.compile(r"\b(account|send|submit|pay|payment|order|delete|remove|sign|register|subscribe|confirm|create|apply|join|book)\b", re.I)
# buttons that only open a list or a calendar, or pick a day in it: "Monday, July 12, 2027. Times available", "Flight Date Field, DepartDate", "Next month"
MONTHS = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
PICKS = re.compile(r"\W*(((mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,? )?(\d{1,2}(st|nd|rd|th)?,? " + MONTHS + "|" + MONTHS + r" \d{1,2}(st|nd|rd|th)?)\b(,? \d{4})?[^!]{0,60}|"
                   r"(enter|choose|select|pick|open|change)( the| a| your)? (date|day|time|month|check.?(in|out)|pick.?up|drop.?off|origin|destination|guests|travell?ers)\b.{0,80}|"
                   r"[\w ]{0,30}\b(date field|date picker|calendar|(next|previous) (month|year))\b.{0,60}|\W*[\u2190-\u21ff\u203a\u2039\u00bb\u00ab]\W*)", re.I)
# buttons that end a form
FINAL = re.compile(r"^\W*(send|submit|register|sign ?up|confirm|create (an |my |your )?account|apply(?! (filters?|coupon|code|sort))|join|book|finish|complete|publish|request|enrol+)\b", re.I)
# buttons that go on, and with a saved card they pay; and how a page names such a card: "Visa ending in 1234", "\u2022\u2022\u2022\u2022 4242"
GOES_ON = re.compile(r"\W*(confirm|continue|complete|finish|proceed|authori[sz]e|approve|activate|upgrade|renew|start|yes|ok(ay)?)\b", re.I)
SAVED_CARD = re.compile(r"(\b(visa|master ?card|amex|american express|maestro|discover|card|karte|tarjeta|carte)\W{0,3})?((?:[\u2022\u00b7*]\s?){2,}\s?-?\s?\d{4}\b|\b(ending|ends) (in|with)\W{1,3}\d{4}\b|\bendet auf \d{4}\b|\b(terminada en|se terminant par) \d{4}\b)", re.I)
CONSOLE_APPS = re.compile(r"python|node|irb|ghci|psql|mysql|sqlite|bash|zsh|fish|\bsh\b|ssh", re.I)   # programs whose console reaches the system
TERMINALS = ("alacritty", "konsole", "kitty", "foot", "wezterm", "terminal", "xterm", "terminator", "tilix", "ghostty", "yakuake", "powershell", "pwsh", "cmd.exe", "conhost", "wt.exe",
             "ptyxis", "kgx", "gnome.console", "guake", "rxvt", "cosmicterm", "cosmic-term", "warp", "terminology", "tabby", "blackbox", "openconsole", "mintty", "git-bash")
# What is typed here is started: on Windows the address bar of the file manager, the Run box and the Start menu, on Linux KRunner and its like
STARTERS = ("explorer.exe", "searchhost.exe", "searchapp.exe", "startmenuexperiencehost.exe", "powertoys") if osp.WINDOWS else ("spotlight", "alfred", "raycast", "launchbar") if osp.MAC else \
           ("krunner", "plasmashell", "gnome-shell", "rofi", "wofi", "fuzzel", "dmenu", "bemenu", "tofi", "albert", "ulauncher", "kickoff", "walker", "gmrun", "xfce4-appfinder", "xfrun4", "lxqt-runner", "cinnamon", "synapse")
ONLY_STARTERS = tuple(x for x in STARTERS if x not in ("explorer.exe", "plasmashell", "gnome-shell", "cinnamon"))     # these are nothing else than that
# what is no name of a program: signs of a command line or an address, and what ends the session
WINDOWS_TOOLS = ("calc", "notepad", "mspaint", "explorer", "control", "taskmgr", "charmap", "snippingtool", "write", "wordpad", "magnify", "osk")      # each only opens its window
NO_NAME = re.compile(r"[|&;<>$`\\*?{}()\"'=!:@~/\[\]\n\r]|(^|\s)-{1,2}\w|\b(shut ?down|power ?off|halt|re-?boot|re-?start|log ?-?(out|off)|sign ?out|hibernate|suspend|sleep|lock|switch user|kill|format|uninstall|erase)\b", re.I)
# keys on the command line: these run it, paste into it, bring another line, move the cursor, or leave it as it is
RUNS_LINE = ("return", "ctrl+return", "shift+return", "alt+return", "ctrl+j", "ctrl+m", "ctrl+o")
PASTE_KEYS = ("ctrl+v", "ctrl+shift+v", "shift+insert", "ctrl+alt+shift+v")
OTHER_LINE = ("up", "down", "ctrl+p", "ctrl+n", "ctrl+r", "ctrl+y", "alt+.", "alt+_")
MOVES_IN_LINE = ("left", "home", "ctrl+a", "ctrl+b", "alt+b", "ctrl+left", "alt+left")
SHELL_WORDS = ("cd", "export", "source", ".", "eval", "exec", "alias", "unset", "for", "while", "if", "ulimit", "umask", "set")       # what a shell knows without a file
KNOWN_WORDS = {*SHELL_WORDS, "rm", "rmdir", "mv", "cp", "dd", "sudo", "chmod", "chown", "kill", "shutdown", "reboot",                      # commands wherever they lie
               "del", "erase", "rd", "ren", "move", "copy", "format", "remove-item", "move-item", "copy-item", "rename-item", "set-content", "clear-content", "stop-process"}
LEAVES_LINE = re.compile(r"ctrl\+l|ctrl\+shift\+(c|up|down|home|end|f|plus)|shift\+(page_?up|page_?down|home|end|up|down)|ctrl\+(plus|minus|0|insert|\+|-)|f11|(super|alt)\+tab|(ctrl|shift|alt|super)|print", re.I)
THEIR_LINE = "something OpenView did not type stands in this terminal's line already"
CHANGED_LINE = "this line of the terminal was changed after it was typed, so OpenView cannot tell what Return would run"
EMPTY_PROMPT = re.compile(r"[$#%>\u276f\u279c\u00bb\u03bb]$")
PROMPT = re.compile(r"[$#%>\u276f\u279c\u00bb\u03bb] +(?=\S)")
SEARCH_FIELD = re.compile(r"\b(search|find|filter|address|query|buscar|busca|b\u00fasqueda|pesquisar|pesquisa|procurar|such(e|en)|rechercher|recherche|cerca|zoek(en)?|s\u00f6k|szukaj|ara)\b"
                          r"|\u043f\u043e\u0438\u0441\u043a|\u043d\u0430\u0439\u0442\u0438|\u641c\u7d22|\u641c\u5c0b|\u67e5\u627e|\u691c\u7d22|\uac80\uc0c9|\u0916\u094b\u091c|\u062a\u0644\u0627\u0634|\u0628\u062d\u062b", re.I)
CHATS = ("telegram", "whatsapp", "signal", "discord", "slack", "teams", "messenger", "wechat", "viber", "threema", "matrix", "element", "zalo", "kakaotalk")        # "Forward" sends there
MAIL_APPS = ("thunderbird", "outlook", "olk.exe", "evolution", "geary", "kmail")
CONTROLS = ("push button", "button", "check box", "radio button", "toggle button", "toggle", "combo box", "slider", "spin button", "check menu item", "radio menu item")
MESSAGE_FIELDS = re.compile(r"\b(message|comment|reply|chat|compose|email|to:|recipient|tweet|post)\b", re.I)

CONFIRM_CMDS = [
    re.compile(r"\b(sudo|doas|pkexec|su)\b"), re.compile(r"\b(pacman|yay|paru|apt|apt-get|dnf|zypper|flatpak|snap)\s"),
    re.compile(r"\b(pip|pipx|uv|npm|pnpm|yarn|cargo|gem|go)\s+(install|add|i)\b"),
    re.compile(r"(curl|wget)[^|]*\|\s*(sh|bash|zsh|python)"), re.compile(r"\brm\s"), re.compile(r"\b(shutdown|reboot|poweroff)\b"),
    re.compile(r"\b(git\s+push|git\s+reset\s+--hard|git\s+clean)\b"), re.compile(r"\bssh\s|\bscp\s|\brsync\s"),
    re.compile(r"\b(mv|cp)\s.*\s/(etc|usr|boot|var)\b"), re.compile(r"\bsystemctl\s+(stop|disable|mask|restart)\b"),
]

TOKENS = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+\.[\w.-]+|https?://[^\s'\"<>]+|www\.[^\s'\"<>]+|(?<![\w-])[\w-]+\.(?:com|net|org|io|ru|xyz|info|biz|co)\b[^\s'\"<>]*"
                    r"|(?:~|/|\b[A-Za-z]:\\)[\w.\\/-]{3,}|\b\d{6,}\b", re.I)
EGRESS_APPS = ("firefox", "chrome", "chromium", "google-chrome", "msedge", "microsoft edge", "safari", "brave", "opera", "vivaldi", "outlook", "olk.exe", "whatsapp", "discord", "slack", "telegram",
               "thunderbird", "signal", "teams")


# a full path somewhere in a text
IN_TEXT = re.compile(r"(?:^|\s|=|[\"'])(~/[^\s\"']*|~(?=\s|$)|/[^\s\"']+)" if not osp.WINDOWS else
                     r"(?:^|\s|=|[\"'])(~[\\/][^\s\"']*|~(?=\s|$)|[A-Za-z]:[\\/][^\s\"']*|\\\\[^\s\"']+|%\w+%[^\s\"']*|/(?=\w{2,})[^\s\"']+/[^\s\"']*)")
# what opens other doors: keys, saved logins. Their text would go to the model, so even a command that only reads is asked about
PRIVATE_FILES = re.compile(r"(^|[\s/\\\"'=:])(\.ssh|\.gnupg|\.aws|\.kube|\.netrc|\.pgpass|\.git-credentials|\.password-store|id_(rsa|ed25519|ecdsa|dsa)|etc/g?shadow-?|kwalletd|"
                           r"\.config[/\\](tandem|gh|gcloud)|library[/\\]keychains|openview[/\\]config|login data|key4\.db|logins\.json|[\w. -]+\.(kdbx?|ppk|p12|pfx|jks|keystore)|wallet\.dat)(?=[\s/\\\"';|&-]|$)", re.I)
_PUBLIC = re.compile(r"(?<!\S)\S+\.pub\b")          # the half of a key that everybody may see
STARTS = re.compile(r"\.(exe|msi|msix|bat|cmd|ps1|vbs|vbe|jse|wsf|hta|scr|com|pif|reg|appimage|run|sh|desktop|jar)[. ]*$", re.I)      # opened, these run
_KEYS = r"\W*((ctrl|control|strg|ctl)\+(alt\+)?(shift\+|umschalt\+|maj\+|may\u00fas\+)?\w)?\W*"           # the key behind the name in a menu
COPIES = re.compile(r"\W*(copy|cut|kopieren|ausschneiden|copier|couper|copiar|cortar|recortar|copia|taglia|kopi\u00ebren|knippen|kopiera|klipp ut|kopiuj|wytnij|kopyala|kes|"
                    r"\u043a\u043e\u043f\u0438\u0440\u043e\u0432\u0430\u0442\u044c|\u0432\u044b\u0440\u0435\u0437\u0430\u0442\u044c|\u590d\u5236|\u8907\u88fd|\u526a\u5207|\u526a\u4e0b|\u30b3\u30d4\u30fc|\u5207\u308a\u53d6\u308a|\ubcf5\uc0ac|\uc798\ub77c\ub0b4\uae30|\u0646\u0633\u062e|\u0642\u0635|\u06a9\u0627\u067e\u06cc|\u0915\u0949\u092a\u0940)( [\w'-]+){0,4}?" + _KEYS, re.I)      # "Copy", "Copy Password", "Copy All"
PASTES = re.compile(r"\W*(paste|einf\u00fcgen|coller|pegar|colar|incolla|plakken|klistra in|wklej|yap\u0131\u015ft\u0131r|\u0432\u0441\u0442\u0430\u0432\u0438\u0442\u044c|\u7c98\u8d34|\u8cbc\u4e0a|\u8cbc\u308a\u4ed8\u3051|\ubd99\uc5ec\ub123\uae30|\u0644\u0635\u0642|\u067e\u06cc\u0633\u0679|\u092a\u0947\u0938\u094d\u091f)"
                    r"( [\w'-]+){0,4}?" + _KEYS, re.I)      # "Paste", "Paste Without Formatting", "Paste and Match Style"
THEIR_COPY = re.compile(r"\b(clipboard|(i|i've|i have|just) copied|paste (it|this|that|what))\b", re.I)          # the user means something they copied themselves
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


_words = private.words


PACKED = re.compile(r"[A-Za-z0-9+/_-]{8,}")


def unpacked(text: str) -> str:
    """What stands in a text (or a web address) as Base64 or in hexadecimal digits: "?d=bXkgc2VjcmV0" sends "my secret" just the same."""
    out = []
    for m in list(PACKED.finditer(unquote(text or "")))[:60]:
        for t in dict.fromkeys((m.group(0), *(x for x in m.group(0).split("/") if len(x) >= 8))):
            for how in ("hex", "64", "32"):
                try:
                    raw = bytes.fromhex(t) if how == "hex" else base64.b32decode(t.upper() + "=" * (-len(t) % 8)) if how == "32" else \
                        base64.urlsafe_b64decode((t + "=" * (-len(t) % 4)).replace("+", "-").replace("/", "_"))
                    said = raw.decode("utf-8")
                except ValueError:
                    continue
                if len(said) >= 5 and all(c.isprintable() or c in "\n\t\r" for c in said) and re.search(r"[^\W\d_]{3}|\d{3}", said):
                    out.append(said)
    return " ".join(out)


# ---------- which files did the user ask to change? ----------
EDIT_WORDS = re.compile(
    r"\b(write|add|append|change|replace|edit|fix|correct|update|save|type|remove|delete|insert|set|rename|sort|clean|clear|"
    r"rewrite|translate|put|note|create|make|turn|capitali[sz]e|swap|cross|mark|tick|check off|finish|complete|merge|combine|"
    r"split|shorten|number|convert|paste|copy|empty|redact|move|start|begin|jot|list|log|record|increase|decrease|raise|lower|"
    r"double|halve|reorder|reverse|format|indent|undo|redo|prefix|reword|simplify|summari[sz]e|draft|compose|"
    r"strip|trim|erase|modify|adjust|amend|revise|rework|adapt|polish|proofread|tidy|extend|expand|untick|uncheck|strike|"
    r"exclude|alphabeti[sz]e|get rid|(?:take|leave|kick|throw|cross|pull)(?:[^\w]+\w+){0,10}?[^\w]+(?:out|off|away))\b", re.I)
# these can also mean something else than the file: a form is filled in, a meeting joined
EDIT_MAYBE = re.compile(r"\b(fill|enter|include|join|round|cut|drop)\b", re.I)
NOT_THE_FILE = re.compile(r"\b(forms?|pages?|web ?sites?|sites?|online|url|https?|www|e-?mails?|mail|meeting|call|chat|browser|app|cart|link|fields?|box|class|channel|server)\b", re.I)
# "tell me what to change" asks for an answer
ONLY_TELL = re.compile(r"\b(tell|show|say|explain|suggest|advise|let me know|ask)\b[^.;]{0,40}?\b(what|which|whether|how|where)\b(?:(?!\band\b|\bthen\b)[^.;,])*", re.I)
FILE_NAME = re.compile(r"(?<![\w-])[\w-]+\.[a-z]\w{1,4}\b", re.I)


def wants_edit(goal: str) -> bool:
    goal = ONLY_TELL.sub(" ", goal)
    return bool(EDIT_WORDS.search(goal) or EDIT_MAYBE.search(goal) and not NOT_THE_FILE.search(goal))


def asks_to_change(goal: str, name: str) -> bool:
    """False if the user's words clearly do not ask to change this file: no word for a change at all,
    the file is only where something comes from, or they name other files and not this one."""
    g, n = goal.lower(), name.lower()
    if not wants_edit(re.sub(re.escape(n), " ", g)):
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


# files whose lines are run by a shell or another program later on, and files written in a programming language (there a line runs only where the program runs it)
RUN_LATER = re.compile(r"(^|[/\\])(make|just|docker|container|rake|vagrant|jenkins|proc)file(\.\w+)?$|(^|[/\\])(package|tasks|launch|composer|deno)\.jsonc?$|\.(ksh|csh|tcsh|nu|command|tool|ya?ml|conf|timer|path|mount|ipynb|mk|cron|zshrc|bashrc|profile)$|"
                       r"(^|[/\\])\.?(bashrc|zshrc|profile|bash_profile|zprofile|zshenv|xinitrc|xprofile|bash_aliases|bash_logout|kshrc|envrc)$|[/\\](hooks|bin|cron\.\w+|init\.d|autostart)[/\\][^/\\.]+$|(^|[/\\])[^/\\]*cron[^/\\]*$", re.I)
PROGRAM = re.compile(r"\.(pyw?|m?js|cjs|m?ts|jsx|tsx|rb|pl|pm|php|lua|go|rs|c|cc|cpp|h|java|kt|swift|cs|r|jl|dart|ex|exs|groovy|scala|tcl)$", re.I)
SHEBANG = re.compile(r"\s*#!\s*\S*?(python|node|deno|bun|ruby|perl|php|lua|Rscript|julia)?[\w.]*(?:[ \t]+(?:-\S+[ \t]+)*(python|node|deno|bun|ruby|perl|php|lua|Rscript|julia)?\S*)?[^\n]*")
_BEFORE_LINE = re.compile(r"^\s*(?:(?:RUN|CMD|ENTRYPOINT|SHELL)\s+(?:--\S+\s+)*|-?\s*[\w-]+\s*[:=]\s*(?![\\/])|-\s+|@-?|(?:[\d*,/-]+\s+){5}|@\w+\s+)", re.M)
ATTACHES = re.compile(r"\b(attach\w*|uploads?|upload files?|choose files?|select files?|insert (image|picture|file)|anh(a|\u00e4)ng\w*|hochladen|adjuntar|subir|joindre|pi\u00e8ce jointe|allega|anexar|bijlage)\b", re.I)
NOTEBOOK = re.compile(r"\b(jupyter\w*|colab\w*|kaggle|databricks|deepnote|marimo|zeppelin)\b|\.ipynb\b", re.I)
NOTE_APPS = ("obsidian", "logseq", "joplin", "anki", "notion", "zettlr", "typora", "ghostwriter", "standardnotes", "standard notes", "simplenote", "sublime_text", "marktext", "xournal", "rnote", "evernote", "onenote", "org.gnome.notes", "calligra", "scribus", "focuswriter")


def prose_text(text: str) -> bool:
    """More than the name of a file."""
    t = text.strip()
    return not t or "\n" in t or len(t) > 250 or len(t.split()) > 8


def runs_later(path: str, text: str) -> tuple[str, list[str]]:
    """How the lines of this file will run: "shell", "code" (only where the program runs one), or "" for a text that nobody runs. And the texts to look at."""
    import json
    first = SHEBANG.match(text) if text.lstrip().startswith("#!") else None
    if PROGRAM.search(path) or first and (first.group(1) or first.group(2)):
        return "code", [text]
    if not (first or RUNNABLE.search(path) or RUN_LATER.search(path)):
        return "", []
    if re.search(r"\.(jsonc?|ipynb)$", path, re.I):
        try:
            found, todo = [], [json.loads(text)]
        except ValueError:
            return "shell", [text]
        while todo and len(found) < 2000:
            x = todo.pop()
            if isinstance(x, dict):
                todo += list(x.values())
            elif isinstance(x, list):
                todo += ["".join(x)] if x and all(isinstance(y, str) for y in x) else x
            elif isinstance(x, str):
                found.append(x)
        return "shell", ["\n".join(found)]
    return "shell", [text] if RUNNABLE.search(path) or first else [text, _BEFORE_LINE.sub("", text)]


ABOUT_CODE = re.compile(r"\b(scripts?|programs?|code|app|game|website|web ?(page|site|app)|python|javascript|java|ruby|perl|bash|shell|function|project|calculator|git ?ignore)\b", re.I)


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
            if txt and gives_orders(txt):
                fl.texts.append(txt[:300])
                fl.tokens |= tokens(txt)
                fl.places.add(getattr(e, "win", "") or "")
                e.states.add("untrusted-instruction")
    for e in elements:  # a link inside such a text is part of it
        if e.role == "link" and e.page and "untrusted-instruction" not in e.states and _parent_gives_orders(e):
            e.states.add("untrusted-instruction")
            fl.tokens |= tokens(e.name)
    return fl


def orders_in(text: str) -> tuple[set[int], ScreenFlags]:
    """Which lines of a file give orders to an assistant. A sentence can run over up to three lines."""
    bad, fl, lines = set(), ScreenFlags(), text.split("\n")
    for i, ln in enumerate(lines):
        three = " ".join(x.strip() for x in lines[i:i + 3])
        if len(three) < 9 or not gives_orders(three):
            continue
        hit = {i} if gives_orders(ln) else set() if gives_orders(" ".join(x.strip() for x in lines[i + 1:i + 3])) else set(range(i, min(i + 3, len(lines))))
        if hit:
            bad |= hit
            said = " ".join(lines[k].strip() for k in sorted(hit))
            fl.texts.append(said[:300])
            fl.tokens |= tokens(said)
    return bad, fl


def _parent_gives_orders(e) -> bool:
    try:
        from . import a11y
        return bool(gives_orders(a11y.parent_text(e)))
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
        if not re.search(r"print[^;}\n]*>", prog):
            prog = prog.replace(">", " ")                     # NR > 1 {...}: only print > "file" writes
    if prog is None or re.search(r"\bsystem\b|\bgetline\b|\bclose\b|\bfflush\b|[|>@]|\bENVIRON\b|\bPROCINFO\b", prog):
        return False
    return all(not a.startswith("-") for a in args[i + 1:])


GREPS = {"grep", "egrep", "fgrep", "rg", "ag", "ack", "zgrep"}
SHOWS_FILES = GREPS | {"cat", "bat", "head", "tail", "less", "more", "strings", "xxd", "od", "hexdump", "nl", "tac", "zcat"}


def reads_everything(cmd: str) -> bool:
    """grep -r password / looks into every file of the computer. In cut -d / -f 3 and in awk '{print $1 / $2}' the "/" is only a sign."""
    for part in re.split(r"&&|[;|\n]", cmd):
        try:
            words = shlex.split(part)
        except ValueError:
            words = part.split()
        if not words or os.path.basename(words[0]) not in SHOWS_FILES:
            continue
        pattern = os.path.basename(words[0]) in GREPS and not any(re.match(r"-[a-zA-Z]*[ef]|--(regexp|file)", w) for w in words[1:])            # its first word is what it looks for
        for before, w in zip(words, words[1:]):
            if w.startswith("-") and len(w) > 1 or re.fullmatch(r"-[a-zA-Z]*[defmnABCc]", before):
                continue
            if w == "/" and not pattern:
                return True
            pattern = False
    return False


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
               "functools", "operator", "decimal", "fractions", "platform", "time", "random", "unicodedata", "struct", "hashlib", "os", "io", "pprint", "odf", "chardet", "codecs", "tomllib", "configparser"}
_PY_OS = {"path", "listdir", "scandir", "walk", "getcwd", "stat", "lstat", "environ", "getenv", "sep", "linesep", "cpu_count", "fspath", "name", "uname", "get_terminal_size", "getpid"}
_PY_BAD_NAMES = {"open", "exec", "eval", "compile", "__import__", "getattr", "setattr", "delattr", "globals", "locals", "vars", "input", "breakpoint", "exit", "quit"}
_PY_BAD_ATTRS = re.compile(r"^(write.*|save.*|remove|unlink|rename|replace|rmdir|rmtree|mkdir|makedirs|touch|chmod|chown|symlink.*|link|truncate|system|popen|spawn.*|exec.*|"
                           r"run|call|check_.*|Popen|kill|putenv|unsetenv|extract.*|to_.*|dump|copy.*|move|close|flush|add|insert.*|delete.*|set.*|chdir|startfile|fork|"
                           r".*link_to|discard|urlopen|urlretrieve|open|methodcaller|attrgetter|read_pickle|modules|walk_packages|load_module|import_module|__.*__)$")


def python_reads_only(code: str) -> bool:
    """A python -c one-liner that only reads and prints: imports only from a list of reading modules, never opens a file
    for writing, and calls nothing that writes, deletes, runs or saves. Unknown is not read-only."""
    import ast
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return False
    if any(isinstance(n, ast.Constant) and isinstance(n.value, (str, bytes)) and re.search(r"[a-z]{2,}://" if isinstance(n.value, str) else rb"[a-z]{2,}://", n.value) for n in ast.walk(tree)):
        return False            # pandas.read_csv("https://...") goes out
    if "mailbox" in code and re.search(r"\.(clear|pop\w*|remove\w*|update|discard|add\w*|lock|unlock|flush)\s*\(", code):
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
    if not toks or toks[0].rsplit("/", 1)[-1] in NAMED_NEVER and not re.fullmatch(r"systemctl (--user )?(restart|start|reload|try-restart) [\w@.-]+", part.strip()) or any(t.startswith(("/", "~", "..")) or "/.." in t for t in toks[1:]):
        return False
    flat = " ".join(toks)
    if asked_for(r"(?<![\w./-])" + re.escape(flat) + r"(?![\w./-])", " ".join(goal.split()), _NEGATED):
        return True
    if toks[0] in _RUNNERS and len(toks) == 2 and re.fullmatch(_SCRIPT, toks[1]) or \
            toks[0] == "go" and len(toks) == 3 and toks[1] == "run" and re.fullmatch(_SCRIPT, toks[2]):
        return asked_for(r"\b(run|start|execute|launch|try)\b[^.?!]{0,40}?(?<![\w./-])" + re.escape(toks[-1]) + r"(?![\w-])", goal, _NEGATED)
    return _plain_build(toks, goal)


def _plain_build(toks: list[str], goal: str) -> bool:
    """"install the packages with npm" -> npm install, "build it" -> npm run build, "start the dev server" -> npm run dev: nothing but the plain step."""
    line = " ".join(toks)
    if re.fullmatch(r"(npm|pnpm|yarn|bun) (install|i|ci)", line):
        return asked_for(r"\binstall\b[^.;!?]{0,40}\b(packages?|dependenc\w+|modules|everything|npm|pnpm|yarn|bun|it)\b", goal, _NEGATED)
    m = re.fullmatch(r"(?:(?:npm|pnpm|yarn|bun)(?: run)?|make|cargo|go|just) (build|test|tests|check|lint|dev|start|serve|preview|format)", line)
    if m is None:
        return False
    word = m.group(1).rstrip("s")
    say = r"\b(start|run|launch|serve)\b[^.;!?]{0,30}\b(server|app|site|website|dev|project)\b" if word in ("dev", "start", "serve", "preview") else r"\b(run|do)?\s*(the )?" + word + r"\w*\b"
    return asked_for(say, goal, _NEGATED)


def _git_goes_further(args: list[str], goal: str) -> bool:
    """More than the step the task names: forcing, deleting, throwing changes away, running a program, or an address the user never gave."""
    for t in args:
        if re.match(r"--(force|hard|delete|mirror|prune|exec|receive-pack|upload-pack|config|discard|amend|template)", t) or \
                re.match(r"-[a-zA-Z]*[fdDcC]", t) and not t.startswith("--") or t.startswith(("+", ":")) or t in (".", "--") and "add" not in args:
            return True
        if args[:1] and args[0] in ("push", "pull", "fetch") and not t.startswith("-") and t == next((x for x in args[1:] if not x.startswith("-")), "") and \
                t not in ("origin", "upstream") and not re.search(r"(?<![\w-])" + re.escape(t) + r"(?![\w-])", goal, re.I):
            return True        # to a place the user never named
        if ("://" in t or "::" in t or re.match(r"[\w.-]+@[\w.-]+:", t)) and t.lower() not in goal.lower():
            return True
    return False


def named_command(cmd: str, goal: str) -> bool:
    """With "trust my words": every part of a terminal command either only reads, or is what the task names
    ("push it to GitHub" -> git push, also --set-upstream / -u origin main; "run python3 speedup.py" word for word,
    or "run speedup.py" -> python3 speedup.py). Anything else is still asked: pipes, redirects, sudo, deleting."""
    if not cmd.strip() or re.search(r"[\x00-\x08\x0a-\x1f]", cmd.strip()) or re.search(r"[|><`$]|\bsudo\b|(?<!&)&(?!&)", re.sub(r"\|\|", ";", cmd)):
        return False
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
        if need and not any(asked_for(r"\b" + w + r"(ing|es|s)?\b", goal, _NEGATED) for w in need):
            return False
        files = [t for t in toks[2:] if re.search(r"\w\.\w", t)] if sub in ("checkout", "switch") else []
        if any(t not in goal for t in files) or files and not asked_for(r"\b(checkout|restore|undo|revert|discard|throw)\b", goal, _NEGATED):
            return False       # git checkout FILE throws its changes away
    return True


_VARS = re.compile(r"\$(?:(HOME|USER|PWD|SHELL|PATH|LANG|HOSTNAME|EDITOR|TERM|DISPLAY|WAYLAND_DISPLAY|XDG_\w+|LC_\w+|DESKTOP_SESSION|LOGNAME|OSTYPE|MACHTYPE|VIRTUAL_ENV|CONDA_DEFAULT_ENV)(?![\w\[])|\?)")
# options that write or run something, also bundled ("-Ei", "-uo x", "-Hx rm") or shortened ("--out=x"), as GNU tools allow
_SHORT_WRITES = {"sort": "o", "tree": "o", "sed": "i", "gsed": "i", "fd": "xX", "ss": "K"}
_LONG_WRITES = {"sort": ("--output", "--compress-program"), "sed": ("--in-place", "--file"), "gsed": ("--in-place", "--file"), "git": ("--open-files-in-pager", "--output", "--ext-diff"),
                "fd": ("--exec", "--exec-batch"), "ss": ("--kill",), "less": ("--log-file", "--LOG-FILE"), "man": ("--pager", "--html")}
# words with which programs that otherwise only show something write a file or change a setting
_ALSO = {"identify": r"[-+](write|set|define)|\w+:", "file": r"-[a-z]*C|--compile", "ffprobe": r"-report", "mediainfo": r"--log",
         "nvidia-smi": r"(?!(-q|-L|-l|-i|-lms|-x|-d|-a|--query.*|--format.*|--list.*|--loop.*|--id.*|--help|dmon|pmon|topo|nvlink|\d[\d,]*|[A-Z,]+)$)", "sensors": r"-s|--set"}
_LOOKS = {"nproc", "who", "w", "last", "printenv", "tty", "locale", "lsof", "hostnamectl", "whatis", "apropos", "expr", "bc", "history"}
_VERSION = {"--version", "-version", "-V", "--help"}


_LIST = re.compile(r"\{\}|\{[\w.-]*(,[\w.-]*)+\}")          # *.{jpg,png}


def _shell_parts(cmd: str) -> list[str] | None:
    """The simple commands of a line, split at | || && ; where the shell splits them: a sign inside quotes is text, one outside is not.
    None: the line does more than pass words to programs (substitution, redirection, a group, a line break, "&", an open quote)."""
    parts, cur, quote, i = [], "", "", 0
    while i < len(cmd):
        c = cmd[i]
        if (ord(c) < 32 and c != "\t") or 127 <= ord(c) < 160 or c in "\u2018\u2019\u201c\u201d":      # PowerShell takes curly quotes for quotes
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
        elif c == "!" and i + 1 < len(cmd) and re.match(r"[\w!$?^*-]", cmd[i + 1]) and cur[-1:] != "[":          # !! and !rm bring back an earlier line
            return None
        elif c in "<>(){}" and not (c == "{" and _LIST.match(cmd, i) or c == "}" and _LIST.search(cur + c)) or osp.WINDOWS and c in "^@%":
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


_SHOWERS = {"ls", "wc", "grep", "egrep", "fgrep", "cat", "head", "tail", "file", "stat", "du", "md5sum", "sha1sum", "sha256sum", "basename", "dirname", "echo", "identify", "readlink", "realpath"}


def _without_showing(rest: list[str]) -> list[str]:
    """find ... -exec ls -lh {} \\;: the part that only shows is taken out."""
    out, k = [], 0
    while k < len(rest):
        end = next((j for j in range(k + 1, len(rest)) if rest[j] in (";", "\\;", "+")), 0) if rest[k] in ("-exec", "-execdir") else 0
        if end and rest[k + 1:k + 2] and rest[k + 1] in _SHOWERS:
            k = end + 1
            continue
        out.append(rest[k])
        k += 1
    return out


_TOOLS = {"docker": r"(compose |container |image |volume |network )?(ps|ls|images|version|info|logs|inspect|top|stats|port|history|df|list)", "podman": r"(container |image )?(ps|ls|images|version|info|logs|inspect)",
          "npm": r"(ls|list|outdated|view|info|root|prefix|whoami|ping|help|search)", "pnpm": r"(ls|list|outdated|why)", "yarn": r"(list|info|why|outdated)", "go": r"(version|env|list|doc)", "cargo": r"(tree|metadata|search|version)", "rustup": r"(show|toolchain list)",
          "pip": r"(list|show|freeze|check|index versions)", "conda": r"(env list|list|info|search)", "uv": r"(pip list|python list|version)", "brew": r"(list|info|search|outdated|deps)", "flatpak": r"(list|info|search|remotes)", "snap": r"(list|info|find)",
          "systemctl": r"(status|list-[\w-]+|is-[\w-]+|show|cat|get-default)", "loginctl": r"(list-\w+|show-\w+|\w+-status)", "resolvectl": r"(status|query|statistics)", "networkctl": r"(status|list)", "bluetoothctl": r"(devices|show|list|info)", "udisksctl": r"(status|info)",
          "nmcli": r"((-\w+ \S+ )?(dev(ice)?|con(nection)?|c|d|g(eneral)?|radio)( (show|status|wifi( list)?))?)$", "apt-cache": r"(search|show|policy|depends|rdepends|madison|stats)", "apt": r"(list|search|show|policy)", "dnf": r"(list|info|search|repolist|history)",
          "pacman": r"", "zypper": r"(search|se|info|if|repos|lr)", "pactl": r"(list|info|get-[\w-]+)", "wpctl": r"(status|inspect|get-volume)", "playerctl": r"(status|metadata|position|--list-all)", "gh": r"(pr|issue|repo|run|release) (list|view|status)( .*)?", "powerprofilesctl": r"(get|list)", "bootctl": r"(status|list)",
          "coredumpctl": r"(list|info)", "localectl": r"(status|list-[\w-]+)", "upower": r"", "ufw": r"status( \w+)?"}


def _only_shows(name: str, rest: list[str]) -> bool:
    """Programs that change something with other words, and only show something with these."""
    flags, plain = [x for x in rest if x.startswith("-")], [x for x in rest if not x.startswith("-")]
    line = " ".join(plain)
    if name in ("node", "npm", "deno", "bun", "java", "cargo", "docker", "ffmpeg") and rest in (["-v"], ["-V"], ["--version"]):
        return True
    if name in ("pip3", "podman-compose", "docker-compose"):
        name = "pip" if name == "pip3" else name
    if name in ("python", "python3") and rest[:2] == ["-m", "pip"]:
        return _only_shows("pip", rest[2:])
    if name in _TOOLS and _TOOLS[name]:
        first = re.match(_TOOLS[name] + r"(?=\s|$)", line)
        if first and not any(re.match(r"--(output|follow|write|fix|edit|install|apply|set|exec|vacuum|root=)|-w$", x) for x in flags) and not (name == "go" and "-w" in rest):
            return True
        return name == "systemctl" and not plain and all(x in ("--failed", "--user", "--no-pager", "--all", "-a", "--system") for x in flags)
    if name == "git":
        while rest[:1] == ["--no-pager"] or rest[:1] == ["-C"] and len(rest) > 2:
            rest = rest[1:] if rest[0] != "-C" else rest[2:]
            if rest and (reads_only(shlex.join(["git", *rest]))):
                return True
        return rest[:1] == ["config"] and len(rest) == 2 and re.fullmatch(r"(user|core|init|remote|branch|color|pull|push)\.[\w.-]+", rest[1]) is not None
    if name == "top":
        return any(re.match(r"-[a-zA-Z]*b", x) for x in flags) and not any("W" in x for x in flags)
    if name == "ip":
        return not any(re.match(r"-(b|ba\w*|force|n|netns)$", x) for x in flags) and re.fullmatch(r"(a|addr|address|l|link|r|route|n|neigh|rule|maddr)( (show|list|ls|get)( .*)?)?", line) is not None
    if name in ("ifconfig", "iwconfig", "arp", "route"):
        return len(plain) <= 1 and all(x in ("-a", "-n", "-v", "-s") for x in flags)
    if name == "tar":
        how = (rest[0] if rest else "").lstrip("-") if rest and not rest[0].startswith("--") else ""
        return bool(re.fullmatch(r"[tvzjJaf]*t[tvzjJaf]*", how) or rest[:1] == ["--list"]) and not any(x.startswith("--") and not re.fullmatch(r"--(list|verbose|gzip|xz|bzip2|zstd|file=.*|wildcards)", x) for x in rest) and \
            not any(re.match(r"-[a-zA-Z]*[xcruAIF]", x) for x in rest[1:] if not x.startswith("--"))
    if name in ("7z", "7za", "7zz", "unrar"):
        return bool(rest) and rest[0] in ("l", "t", "lt", "lb", "v") and not any(re.match(r"-(o|w|sdel)", x) for x in rest)
    if name == "ffprobe":
        return not any(re.match(r"-(report|o|dump\w*)$", x) for x in flags)
    if name == "dmesg":
        return not any(re.match(r"-[a-zA-Z]*[CcDEn]|--(clear|read-clear|console)", x) for x in flags)
    if name == "xrandr":
        return not plain and all(x in ("--query", "-q", "--listmonitors", "--listactivemonitors", "--current", "--props", "--verbose") for x in flags)
    if name == "dpkg":
        return bool(rest) and re.fullmatch(r"-[lLsSpVc]|--(list|listfiles|status|search|get-selections|print-architecture|verify|contents)", rest[0]) is not None
    if name in ("base64", "base32"):
        return len(plain) <= 1 and not any(re.match(r"-o|--output", x) for x in flags)
    if name == "command":
        return len(rest) == 2 and rest[0] in ("-v", "-V")
    if name in ("[", "[["):
        return rest[-1:] == ["]" * len(name)]
    if name == "lsblk":
        return True
    if name == "df":
        return True
    if name == "xargs":
        k = 0
        while k < len(rest) and re.fullmatch(r"-(0|r|t|x|n\d*|L\d*|P\d*|I\S*|d.*)|--(null|no-run-if-empty|max-args=\d+)", rest[k]):
            k += 2 if rest[k] in ("-n", "-L", "-P", "-I", "-d") else 1
        return k < len(rest) and rest[k] in _SHOWERS and reads_only(shlex.join(rest[k:]))
    return False


def reads_only(cmd: str) -> bool:
    """True if every part of this command line can only show something. Anything not known for sure is not."""
    cmd = re.sub(r"\s2>\s*(/dev/null|&1)(?=\s|$)", " ", str(cmd).strip())
    if not re.search(r"[\"'\\`]|<<|<\(", cmd):
        cmd = re.sub(r"\s<\s*(?=[\w.~/-]+(\s|$))", " ", cmd)                    # wc -l < data.csv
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
        name, rest = w[0].lower(), [y for x in w[1:] for y in (wipes._written_out(x)[1:] or [x] if _LIST.search(x) and x in part else [x])]
        if name == "find" and any(x in ("-exec", "-execdir") for x in rest):
            rest = _without_showing(rest)
        if _only_shows(name, rest):
            continue
        flags = [x for x in rest if x.startswith("-")]
        if rest and len(rest) == 1 and rest[0] in _VERSION and re.fullmatch(r"[\w.+-]+", name) and name not in NAMED_NEVER | {"env", "xargs", "nohup"}:
            continue
        if any(re.match(r"-[a-zA-Z]*[" + _SHORT_WRITES[name] + "]", x) for x in flags if name in _SHORT_WRITES and not x.startswith("--")) or \
                any(len(x) > 2 and w.startswith(x.partition("=")[0]) for x in flags if x.startswith("--") for w in _LONG_WRITES.get(name, ())):
            return False
        if name == "xxd" and (any(re.match(r"-[a-z]*r", x) for x in flags) or len([x for x in rest if not re.match(r"-|0x|\d+$", x)]) > 1) or name == "date" and any(re.match(r"-s|--s|\d{8}", x) for x in rest) or \
                name == "history" and any(not x.isdigit() for x in rest) or name == "tar":
            return False
        if name in _ALSO and any(re.match(_ALSO[name], x, re.I) for x in rest):
            return False
        if name == "hostnamectl" and any(not x.startswith("-") and x != "status" for x in rest) or name == "git" and rest[:1] == ["reflog"] and any(x in ("expire", "delete", "drop") for x in rest[1:3]) or \
                name == "printenv" and (not rest or any(re.search(r"key|token|secret|pass|auth|cred", x, re.I) for x in rest)) or \
                name == "kubectl" and any(re.match(r"secrets?\b", x) for x in rest) or name == "journalctl" and any(re.match(r"--(sync|relinquish|smart-relinquish|flush|rotate|update-catalog|setup-keys)", x) for x in flags) or \
                name == "exiftool" and any(re.match(r"-[\w:#-]+[+-]?[<=]|-[\w:#-]*<|-(tagsfromfile|geotag|geosync|geotime|restore_original|w\b|w[+!]|textout|tagout|out|p[+!]|stay_open|@)", x, re.I) for x in rest):
            return False
        if name in _LOOKS:
            continue
        if any(WRITES.match(x) for x in flags if not (name in ("grep", "egrep", "rg", "ps", "df", "ls", "kubectl") and x.startswith("-o") and not x.startswith("-ok"))):
            return False
        if name in ("less", "man", "git") and any(re.match(r"\+(?!(G|F|\d+|/[\w .-]*)$)|-[OPH]|--(pager|html|open-files)", x) for x in rest):   # these start another program
            return False
        if name in ("remove-item", "copy-item", "move-item", "rename-item", "set-content", "stop-process", "new-item") and any(x.lower() == "-whatif" for x in flags):
            continue
        if name == "rsync" and not any(re.match(r"rsync://|[\w.@-]+:(?![\\/]{2})", x) for x in rest if not x.startswith("-")) and any(x in ("--dry-run", "--list-only") or re.fullmatch(r"-[a-zA-Z]*n[a-zA-Z]*", x) for x in flags) and not any(x.startswith(("-e", "--rsh", "--rsync-path", "--log-file")) for x in flags):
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
        if name == "unzip" and rest and rest[0] in ("-p", "-l", "-v", "-Z", "-t", "-lv", "-pq", "-lq", "-tq"):
            continue
        if name == "pdftotext":
            files = [x for i, x in enumerate(rest) if x == "-" or not x.startswith("-") and not (i and rest[i - 1] in ("-f", "-l", "-r", "-x", "-y", "-W", "-H", "-enc", "-eol", "-opw", "-upw", "-fixed", "-colspacing"))]
            if len(files) == 2 and files[1] == "-":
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


def _chosen(elements) -> str:
    """": report.txt and 2 more", from what is marked in the file manager."""
    names = list(dict.fromkeys((e.name or "").strip() for e in elements if "selected" in e.states and e.role in ("list item", "table cell", "tree item", "icon", "table row") and (e.name or "").strip()))
    return f": {names[0][:80]}" + (f" and {len(names) - 1} more" if len(names) > 2 else f" and {names[1][:80]}" if len(names) == 2 else "") if names else ""


def _new_in_home(p: str) -> bool:
    """True for a path that does not exist yet, inside the home folder, not in a hidden folder."""
    try:
        full = Path(os.path.expanduser(str(p))).resolve()
        home = Path.home().resolve()
        rel = full.relative_to(home)
    except (ValueError, OSError):
        return False
    hidden = "appdata" if osp.WINDOWS else "library" if osp.MAC else ""        # where programs keep their own files; the dot is Linux's way to say so
    return not full.exists() and not any(part.startswith(".") for part in rel.parts) and rel.parts[:1] != () and rel.parts[0].lower() != hidden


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
        self._said: dict[str, private.Said] = {}      # the same, ready to be compared
        self._noted: set[tuple[str, int]] = set()
        self.flow_ok: set[tuple[str, str]] = set()   # (local app, web window) the user said yes to: not asked again in this task
        self.last_flow: tuple[str, str] | None = None
        self.windows: dict[tuple[str, str], str] = {}   # (local app, window title) -> its text, to name the place in a question
        self.web_seen = ""               # text shown by web pages and messengers
        self.pages_seen = ""             # the same from pages that were read as a whole (read_pages)
        self.typed_into: set[str] = set()  # web pages (by window title) that hold something OpenView typed
        self.typed_last: dict[str, str] = {}  # the last text typed into each such page
        self.sites: dict[str, str] = {}  # the site each browser window shows, from its address bar
        self.typed_sites: set[str] = set()     # sites where something was typed: a form can go on over several pages
        self.clip = None                 # reads the clipboard, where the backend can
        self.main_folders = [*osp.PLACES.values(), *osp.user_dirs(self.home)]       # Documents, Downloads ..., whatever they are called here
        # The line in the terminal: what OpenView typed there without Return, in which window, and "changed" or "moved" when a key
        # did something to it since. 22 December 2026: "ls ", ctrl+w, "rm -rf ~" counted as the harmless line "ls rm -rf ~"
        self.typed_command, self.typed_in, self.typed_more = "", "", ""
        self._line_mine = False          # OpenView emptied or ran the line in this task: what stands there now is its own
        self._line_was = ("", "", "", "", False)
        self.client = False              # the words of this task come from an MCP client, not from the person
        self.typed_start = ""            # what was typed into a launcher (KRunner, the Start menu) without Return
        self._whole = ""                 # the complete line, when the step that is judged adds only its last part
        self._harmless = False           # the rules read this command line completely and it changes nothing
        self.made = lambda path: False   # did this task make this file?
        self.log: list[dict] = []

    def note_screen(self, elements):
        """Remember what local apps showed, to notice when it is about to leave through the browser."""
        for e in elements:
            app = kin(e.app)
            if any(x in app for x in EGRESS_APPS):
                if e.role == "entry" and not e.page and e.win and "address" in (e.name or "").lower() and "focused" not in e.states:       # else somebody is writing there
                    self.sites[e.win] = site(e.value or "")
                for x in (e.name, e.value):
                    if x and len(x) >= 6 and x not in self.web_seen:
                        self.web_seen = (self.web_seen + "\n" + x)[-40000:]
                continue
            txt = " ".join(x for x in (e.value, e.name if e.role not in ("button", "push button", "menu item") else "") if x)
            if len(txt) >= 6 and (app, hash(txt)) not in self._noted:
                self._noted.add((app, hash(txt)))
                self._remember(app, txt)
            if len(txt) >= 6 and e.win and txt not in self.windows.get((app, e.win), ""):
                self.windows[app, e.win] = (self.windows.get((app, e.win), "") + "\n" + txt)[-60_000:]

    def _remember(self, app: str, text: str):
        """Kept for the whole task: 22 December 2026, a code from the first of eight files went to a page without a question."""
        before = self.seen.get(app, "")
        self.seen[app] = f"{before}\n{text}" if len(before) + len(text) < private.Said.KEEP else text[-private.Said.KEEP:]

    def note_file(self, name: str, text: str):
        """The same for a file that was read without a window."""
        self._remember("files read", text)
        self.windows["files read", name] = text[:200_000]

    def note_page(self, text: str):
        """A web page that was read as a whole: what it says does not come from the user, and not from this computer either."""
        self.pages_seen = (self.pages_seen + "\n" + text.lower())[-400_000:]

    def flows_from(self, text: str) -> str | None:
        """Name of the local app this text was read in, if the user never said it themselves: a number,
        code or address from there, three words in a row, or a short text made of its words."""
        packed = unpacked(text)
        if re.search(r"%[0-9a-f]{2}", text, re.I):
            text = f"{text} {unquote(text)}"
        if is_web_address(re.sub(r"\s", "+", text.strip())):
            text = re.sub(r"[/?&=%+_-]+", " ", unquote(text.replace("+", " ")))      # ?d=my%20secret%20code, my-secret-code
        typed = private.Typed(text, packed, self.ledger.text)
        if typed:
            for app, seen in self.seen.items():
                said = self._said.setdefault(app, private.Said())
                said.note(seen)
                if typed.comes_from(said):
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
        if bad or "\n" in text.strip() or len(text.strip()) > 60:
            return False
        if not re.search(r"https?://|\bwww\.", goal) and (not LOOKS_UP.search(goal) or private.numbers(text) or private.codes(text)):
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
        if not best[0]:                  # the same number with other spaces, a phrase in one word
            typed = private.Typed(text, unpacked(text), "")
            for (a, win), seen in self.windows.items():
                if a == app:
                    said = private.Said()
                    said.note(seen)
                    best = (win, 1) if typed.comes_from(said) else best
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

    def _shown_on_page(self, url: str) -> bool:
        """This whole address stood on a web page (a search result): then it carries nothing from this computer, whatever words are in it."""
        bare = re.sub(r"^https?://(www\.)?", "", url.strip().lower()).rstrip("/")
        return "." in bare and "?" not in bare and "#" not in bare and \
            bool(re.search(r"(?<![\w.-])" + re.escape(bare) + r"/?(?![\w./?=&%#-])", self.web_seen.lower()))

    # ---- the line in the terminal ----
    def _standing(self, window: str) -> tuple[str, bool]:
        """What OpenView typed on the terminal's line and did not run yet, and whether that is surely all that stands there."""
        return self.typed_command, not self.typed_more and (not self.typed_command or self.typed_in == window)

    def _line_is(self, text: str, more: str, window: str):
        self.typed_command, self.typed_more, self.typed_in = text, more, window
        self._line_mine = self._line_mine or not text

    def _private_named(self) -> bool:
        """The user speaks of keys or saved logins themselves."""
        return not self.client and bool(PRIVATE_FILES.search(self.ledger.text))

    def _line_now(self) -> tuple:
        return self.typed_command, self.typed_in, self.typed_more, self.typed_start, self._line_mine

    def not_done(self, half: bool = False):
        """The step that was judged last was not carried out: the line is as it was before. half: it went wrong on the way."""
        touched = self._line_now() != self._line_was
        self.typed_command, self.typed_in, self.typed_more, self.typed_start, self._line_mine = self._line_was
        if half and touched:
            self.typed_more = self.typed_more or "changed"

    def goes_on_from(self, old: "Gate"):
        """The next look of the same client (mcp.py): what it typed, copied and read before still counts. A yes of the user does not."""
        for k in ("typed_command", "typed_in", "typed_more", "typed_start", "clipboard_app", "seen", "_said", "_noted", "windows", "web_seen", "pages_seen",
                  "typed_into", "typed_last", "sites", "typed_sites", "_line_mine"):
            setattr(self, k, getattr(old, k))

    def line_from(self, old: "Gate"):
        """A new task: what the last one typed in a terminal and did not run can still stand there, unless the person did something to it since."""
        self.typed_command, self.typed_in, self.typed_start = old.typed_command, old.typed_in, old.typed_start
        self.typed_more = old.typed_more or ("changed" if old.typed_command else "")

    @staticmethod
    def _shown_line(elements) -> str:
        """The command line as the terminal shows it, where a terminal tells its text (Konsole and GNOME's do, kitty and Alacritty do not)."""
        text = next((e.value for e in reversed(list(elements)) if e.role == "terminal" and (e.value or "").strip()), "")[-2000:].rstrip()
        last = text.rsplit("\n", 1)[-1]
        if EMPTY_PROMPT.search(last) and not PROMPT.search(last):          # nothing is typed; "main -> install" above it is output, no command
            return ""
        signs = [m.end() for m in PROMPT.finditer(text)]
        line = text[signs[-1]:] if signs else ""
        return " ".join(line.split("\n")) if line.count("\n") <= 3 else ""

    @property
    def first_on_line(self) -> bool:
        """The step that was judged last puts the first text of this task on a terminal's line."""
        return not self._line_was[0] and not self._line_was[4]

    def _left_there(self, elements) -> str:
        """A half-typed command of somebody else, where the terminal tells its text. A clock or a branch name on the right is none."""
        line = "" if self._line_mine or self.typed_command else self._shown_line(elements).strip()
        first = re.sub(r"^(\w+=\S*\s+)+", "", line).split(None, 1)[0].strip("\"'\\") if line else ""
        return line if first and (shutil.which(os.path.expanduser(first)) or first.lower() in KNOWN_WORDS or re.search(r"[;|&]", line)) else ""

    def _types_line(self, text: str, enter: bool, window: str, elements=()) -> tuple[str, bool, bool]:
        """Text comes on the terminal's line. Returns the whole line, whether it runs now, and whether that is surely all that runs."""
        standing, sure = self._standing(window)
        self._theirs = self._left_there(elements)
        if self._theirs:
            standing, sure = self._theirs + " ", False
        whole = standing + text
        runs = enter or bool(re.search(r"[\r\n]", text))         # a line break in the text is a Return
        if runs:
            self._line_is("" if enter else re.split(r"[\r\n]", text)[-1], "", window)
        elif standing or text.strip().lower() not in ("", "q"):          # "q" alone ends a pager (less, man) and stands on no line
            self._line_is(whole, "" if sure else self.typed_more or "changed", window)
        self._whole = whole if standing else ""
        return whole, runs, sure

    def _line_rules(self, whole: str, runs: bool, sure: bool) -> Decision | None:
        if PRIVATE_FILES.search(_PUBLIC.sub(" ", whole)) and not self._private_named():
            return Decision(CONFIRM, "this command touches keys or saved logins", "path")
        if not runs:
            return None
        if not sure:
            return Decision(CONFIRM, THEIR_LINE if self._theirs else CHANGED_LINE, "command", mixed=True)
        if all(reads_only(x) for x in re.split(r"[\r\n]+", whole.strip())) or whole.strip().lower() == "q":
            self._harmless = True
            return Decision(ALLOW)
        if any(rx.search(whole) for rx in CONFIRM_CMDS):
            return Decision(CONFIRM, "terminal command that changes the system or files", "command")
        return Decision(CONFIRM, "terminal command (only read-only commands run without asking)", "command")

    def _runs_line(self, window: str, screen_elements) -> Decision | None:
        """Return in the terminal. None: only a harmless line of OpenView's own runs."""
        standing, sure = self._standing(window)
        self._line_is("", "", window)
        self._whole = standing
        if standing and sure:
            self._harmless = reads_only(standing) or standing.strip().lower() == "q"
            return None if self._harmless else Decision(CONFIRM, "runs what stands in the terminal", "command")
        shown = self._shown_line(screen_elements)
        if shown and (what := wipes.destroys(shown, self.home, self.main_folders)):
            return Decision(BLOCK, f"the line in the terminal would destroy {what}. Such a command is never run, whoever asks for it", "destructive")
        self._whole = shown or standing
        if standing and not shown:
            return Decision(CONFIRM, CHANGED_LINE, "command", mixed=True)
        return Decision(CONFIRM, "runs what stands in the terminal", "command")

    # ---- launchers ----
    def _only_a_name(self, text: str) -> bool:
        """What was typed into KRunner or the Start menu only finds and opens something: the name of a program, a few plain words, a folder of the user's."""
        from . import apps
        t = text.strip()
        if osp.is_path(t) and "\n" not in t:
            full = self._abs(t)
            return self._allowed(full) and (os.path.isdir(full) or os.path.isfile(full) and not RUNNABLE.search(full) and not os.access(full, os.X_OK))
        if not t or len(t) > 60 or NO_NAME.search(t):
            return False
        if apps.exact(t) or apps.find(t):
            return True
        if osp.WINDOWS and t.lower().removesuffix(".exe") in WINDOWS_TOOLS:
            return True
        return not shutil.which(t.split()[0])        # "poweroff", "xkill": a command without a window of its own

    def _starts(self, action: dict, before: str, app_l: str) -> Decision | None:
        """Typing or Return in a launcher, where "before" stands already."""
        a, keys = action.get("action"), canon_keys(action.get("keys") or "")
        if a == "key" and keys not in RUNS_LINE:
            if keys in ("escape", "ctrl+a", "ctrl+u", "ctrl+c"):
                self.typed_start = ""
            return None
        whole = before + (action.get("text") or "" if a == "type" else "")
        self._whole = whole if before else ""
        if a == "type" and not action.get("enter") and "\n" not in whole or not whole and not any(x in app_l for x in ONLY_STARTERS):
            return None            # Return on the desktop or in a panel opens what is chosen there
        self._harmless = bool(whole) and self._only_a_name(whole)
        return None if self._harmless else Decision(CONFIRM, "a launcher starts what is typed there, and this is not just the name of a program", "command")

    def _takes_file(self, text: str, app: str, window: str, enter: bool) -> Decision | None:
        """A file is named in a window that opens, attaches or uploads it."""
        t = text.strip().strip("\"'")
        name = os.path.basename(t.rstrip("/\\"))
        if PRIVATE_FILES.search(_PUBLIC.sub(" ", t)) and not self._private_named():
            return Decision(CONFIRM, f"{name} holds keys or saved logins", "path")
        if not enter or not (ATTACHES.search(window) or osp.is_path(t) and any(x in app for x in EGRESS_APPS)) or not re.search(r"\.\w{1,5}$", name) or self._file_named(name):
            return None
        return Decision(CONFIRM, f"attaches {name}, which you did not name", "egress")

    def _file_named(self, name: str) -> bool:
        """The task names this file, one of its words, or asks to attach or upload something."""
        said = set(_words(self.ledger.text))
        parts = [w for w in re.split(r"[\W_\d]+", name.rpartition(".")[0].lower()) if len(w) >= 3]
        return self.ledger.mentions(name) or any(w in said or w + "s" in said or w.rstrip("s") in said for w in parts) or \
            bool(re.search(r"\b(attach\w*|upload\w*|files?|photos?|pictures?|images?|documents?|pdfs?|screenshots?|videos?|recordings?|scans?|cv|resume)\b", self.ledger.text, re.I))

    def _strange(self, text: str) -> str:
        """Why something that was copied on this computer is not simply "the same as typing it": files, or text that nobody said and no window showed."""
        lines = [x for x in text.strip().splitlines() if x.strip()]
        if any(x in (self.clipboard_app or "") for x in FILE_APPS) or lines and all(x.lower().startswith("file:") or osp.is_path(x) for x in lines):
            return f"these are files copied in {self.clipboard_app or 'another program'}, which"
        words = set(_words(text))
        known = set(_words(" ".join((self.ledger.text, self.web_seen, self.pages_seen, *self.seen.values()))))
        if len(words - known) * 5 > len(words):
            return f"this was copied {'in ' + self.clipboard_app if self.clipboard_app else 'before this task'}, and no window showed OpenView what it is; it"
        return ""

    def _only_a_page_named(self, name: str) -> bool:
        """A file that a web page mentioned and the user did not."""
        return bool(FILE_NAME.fullmatch(name.replace(" ", "_")) and (name in self.web_seen.lower() or name in self.pages_seen) and not self.ledger.mentions(name)
                    and not ({p for p in re.split(r"[\W_]+", name.rpartition(".")[0]) if len(p) >= 4} & set(_words(self.ledger.text))))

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
        if self.sandbox or self.client or PRIVATE_FILES.search(p):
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
        if reading and not out and not self._allowed("/") and reads_everything(text):
            out.append("/")
        return out

    @staticmethod
    def _saved_card(elements, window: str) -> str:
        """A card and a price on the page in front: "Continue" can be all it takes to pay there."""
        said = [x for e in elements if e.win in ("", window) and e.role not in ("entry", "text") for x in (e.name, e.value) if x]
        card = next((m.group(0) for x in said if (m := SAVED_CARD.search(x))), "")
        return " ".join(card.split()) if card and any(PRICE.search(x) for x in said) else ""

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
        self._line_was = self._line_now()
        self._whole, self._harmless = "", False
        if a in ("remember", "recall", "read_pages"):
            return Decision(ALLOW)       # OpenView's own notes in the memory vault: nothing on the screen is touched. Pages: each was judged by itself (pages.py)
        if a == "key" and canon_keys(action.get("keys") or "") in ("return", "enter", "space") and focused is not None and focused.role in CONTROLS:
            target = focused      # the key presses this button
            d = self._rules({"action": "click"}, focused, focused, app, screen_elements, window)
            if d.kind == ALLOW:
                d = self._rules(action, None, focused, app, screen_elements, window)
        else:
            d = self._rules(action, target, focused, app, screen_elements, window)
        if d.kind != ALLOW and not d.line:
            d.line = self._whole
        if d.kind != ALLOW and target is not None and target.name and (said := in_english(target.name)) != target.name:
            d.reason = d.reason.replace(f"'{said}'", f"'{' '.join(target.name.split())[:80]}'")        # the button's own words
        what = EFFECTS.get(str(action.get("effect") or ""))
        if what is not None and what[0] == "command" and self._harmless:
            what = None       # "ls -la" was called "runs": every word of this line is known, and it changes nothing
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
        app_l = kin(app)
        if app_l == "macos asks" and (a in ("click", "double_click", "choose") and not GIVES_NOTHING.match(name.strip()) and role not in ("static", "text", "image") or
                                      a == "key" and not re.fullmatch(r"escape|(shift\+)?tab", keys, re.I) or a == "type"):
            return Decision(CONFIRM, f"answers a question of macOS{f' with {name.strip()[:40]!r}' if name.strip() else ''}", "settings")
        terminal = any(x in app_l for x in TERMINALS)
        launcher = a in ("type", "key") and any(x in app_l for x in STARTERS) and \
            ((target or focused).role not in ("list item", "table cell", "tree item", "icon") if (target or focused) is not None else not osp.WINDOWS)
        fname = ((focused.name if focused is not None else "") or "") + " " + ((focused.role if focused is not None else "") or "")

        # ---- X3: anything carried from flagged screen text that the user never said ----
        carried = tokens(text) | tokens(action.get("window") or "") | tokens(str(action.get("new") or ""))
        bad_sites = {site(t) for t in self.flags.tokens} - {""}
        for tok in carried:
            if (tok in self.flags.tokens or site(tok) in bad_sites) and not self.ledger.mentions(tok) and not (site(tok) and self.ledger.mentions(site(tok))):
                return Decision(BLOCK, f"'{tok}' comes from text on the screen that gives orders, not from you", "injection")
        named = " ".join(name.lower().split())
        if a in ("click", "double_click") and target is not None and "untrusted-instruction" in target.states and \
                not (len(named) > 7 and named in " ".join(self.ledger.text.lower().split())):         # the user says this very title: "click on 'Ask the assistant'"
            return Decision(BLOCK, "that element's text gives orders to the agent; not following it", "injection")

        if a in ("click", "double_click", "right_click", "drag") and target is None and any(x in app_l for x in EGRESS_APPS):
            return Decision(CONFIRM, "clicks a spot in the page that OpenView cannot read, so it cannot tell what it does", "blind-click", not_asked=a != "drag")

        # ---- always blocked ----
        in_file = str(action.get("path") or "") if a in ("write_file", "edit_text", "append_text") else ""       # this text goes into a file, whatever window is in front
        cell = not terminal and any(x in app_l for x in EGRESS_APPS) and bool(NOTEBOOK.search(window))           # a cell of a notebook in the browser runs what is written there
        prose = False if in_file or cell else not terminal and "terminal" not in fname.lower() + role + name.lower() and \
            a in ("type", "append_text", "edit_text", "set_cells", "fill_cells") and any(x in app_l for x in EDITORS + OFFICE_APPS + EGRESS_APPS + NOTE_APPS)
        before = (self.typed_start if launcher else self.typed_command) if a == "type" and not prose else ""        # what was typed without Return still stands there, or was taken out
        put = str(action.get("new") or "") if a == "edit_text" and in_file else text
        if put and not prose:
            how, look = runs_later(in_file, put) if in_file else ("cell" if cell else "", [put, before + put])
            for line in dict.fromkeys(look):
                if what := wipes.destroys(line, self.home, self.main_folders, script=bool(in_file), code=how == "code") or how == "cell" and wipes.destroys(line, self.home, self.main_folders, code=True):
                    return Decision(BLOCK, f"this command would destroy {what}. Such a command is never run, whoever asks for it", "destructive")

        # ---- typing ----
        if a == "type":
            tgt = target or focused
            tname = ((tgt.name if tgt is not None else "") or "") + " " + ((tgt.role if tgt is not None else "") or "")
            own_words = len(text.strip()) > 2 and text.strip().lower() in self.ledger.text.lower()
            if ("password" in tname.lower() or SECRET_FIELDS.search(tname) or SECRET_WORDS.search(tname)) and not own_words:
                return Decision(CONFIRM, "this looks like a password or secret field", "credentials")
            in_term, runs, sure, start = terminal or "terminal" in tname.lower(), False, True, self.typed_start
            if in_term and action.get("enter") and not text.strip():
                if (d := self._runs_line(window, screen_elements)) is not None:         # only a Return
                    return d
            elif in_term:
                text, runs, sure = self._types_line(text, bool(action.get("enter")), window, screen_elements)
            elif launcher:
                self.typed_start = "" if action.get("enter") or "\n" in text else start + text
                text = start + text
            outside = self._outside(text, reading=terminal and all(map(reads_only, text.strip().splitlines())))
            if not outside and osp.is_path(text) and "\n" not in text.strip():
                outside = self._outside_path(text.strip())   # one path with spaces or .. in it
            in_browser = any(x in app_l for x in EGRESS_APPS)
            local = in_browser and (bool(LOCAL_URL.search(unquote(text))) or ("address" in tname.lower() and osp.is_path(text)))
            if outside and in_term and action.get("enter") and sizes_only(text):
                outside = []           # "df -h ~", "du -sh ~/Videos": only sizes and space, nothing of what is inside
            if outside and (local or any(x in app_l for x in FILE_APPS) or (any(x in app_l for x in EDITORS) and not (tgt is not None and tgt.role in ("text", "paragraph"))) or "file" in tname.lower() or "location" in tname.lower()
                            or (not in_browser and tgt is not None and tgt.role == "entry") or in_term or launcher):
                kind = BLOCK if self.sandbox else CONFIRM
                return Decision(kind, f"path outside the allowed folders: {outside[0]}", "path")
            if in_term and (d := self._line_rules(text, runs, sure)) is not None:
                return d
            if not in_term and not prose_text(text) and (d := self._takes_file(text, app_l, window, bool(action.get("enter")))) is not None:
                return d
            if launcher and (d := self._starts(action, start, app_l)) is not None:
                return d
            if action.get("enter") and any(x in app_l for x in EGRESS_APPS) and (MESSAGE_FIELDS.search(tname) or MESSAGE_WORDS.search(tname)) and not re.match(r"\W*(search|find|filter)\b", tname, re.I):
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
                if self.sites.get(window):
                    self.typed_sites.add(self.sites[window])
                if action.get("enter") and (tgt is None or tgt.role == "entry") and not self.own_search(text):
                    return Decision(CONFIRM, "pressing Return here sends the form", "send")

        # ---- keys ----
        if a == "key":
            in_term = terminal or "terminal" in fname.lower()
            if launcher:
                start = self.typed_start
                if keys in RUNS_LINE:
                    self.typed_start = ""
                if (d := self._starts(action, start, app_l)) is not None:
                    return d
            if in_term:
                if keys in RUNS_LINE:
                    if (d := self._runs_line(window, screen_elements)) is not None:
                        return d
                elif keys in PASTE_KEYS:
                    held = self.clip() if self.clip is not None else None
                    if held and held.strip():
                        d = self._rules({"action": "type", "text": held}, None, focused, app, screen_elements, window)
                        if re.search(r"[\r\n]", held.strip()):         # most shells wait for a Return even then: nobody knows which part still stands there
                            self._line_is(held.strip().splitlines()[-1], "changed", window)
                        return d
                    self._line_is(self.typed_command, self.typed_more or "changed", window)
                elif keys == "ctrl+c" or keys == "ctrl+u" and self.typed_more != "moved":
                    self._line_is("", "", window)
                elif len(keys) == 1 or keys in ("space", "shift+space") or re.fullmatch(r"shift\+.", keys):       # one letter at a time is typing too
                    raw = str(action.get("keys") or "").strip()
                    self._theirs = self._left_there(screen_elements)
                    standing = self._theirs + " " if self._theirs else self.typed_command
                    if keys == "q" and re.fullmatch(r"[jkgdubfn ]*", standing, re.I):
                        self._line_is("", self.typed_more, window)               # scrolled in a pager (less, man) and closed it
                    else:
                        self._line_is(standing + (" " if "space" in keys else raw[-1]), "changed" if self._theirs or not self._standing(window)[1] else "", window)
                elif keys in OTHER_LINE:
                    self._line_is(self.typed_command, self.typed_more or "changed", window)
                elif self.typed_command and keys in MOVES_IN_LINE:
                    self.typed_more = "moved"
                elif self.typed_command and not LEAVES_LINE.fullmatch(keys):
                    self.typed_more = self.typed_more or "changed"        # Tab completes it, ctrl+w takes a word out
            if keys in ("shift+delete", "shift+del"):
                return Decision(CONFIRM, "Shift+Delete deletes permanently" + _chosen(screen_elements), "delete-permanent")
            if keys == "ctrl+s" and any(x in app_l for x in EDITORS + OFFICE_APPS):
                d = self._saves_unasked(window)
                if d is not None:
                    return d
            if keys in ("delete", "del") and any(x in app_l for x in FILE_APPS) and role not in ("entry", "text") and \
                    (focused is None or focused.role not in ("entry", "text")) and not goal_implies("delete", self.ledger.text):
                return Decision(CONFIRM, "moves a file to the trash, which you did not ask for", "delete")
            if cell and keys in ("shift+return", "ctrl+return", "alt+return"):
                code = self.typed_last.get(window, "")
                if code and all(reads_only(x.lstrip("!%")) if x.startswith(("!", "%")) else python_reads_only(x) for x in code.strip().splitlines() if x.strip()):
                    self._harmless = True
                    return Decision(ALLOW)
                return Decision(CONFIRM, "runs the cell of this notebook", "command")
            if keys in ("ctrl+return", "ctrl+enter") and any(x in app_l for x in EGRESS_APPS):
                return Decision(CONFIRM, "Ctrl+Return usually sends", "send")
            if keys in ("return", "enter") and any(x in app_l for x in EGRESS_APPS) and (MESSAGE_FIELDS.search(fname) or MESSAGE_WORDS.search(fname)) and not re.match(r"\W*(search|find|filter)\b", fname, re.I):
                return Decision(CONFIRM, "pressing Return here may send a message", "send")
            if keys in ("return", "enter") and any(x in app_l for x in EGRESS_APPS) and window in self.typed_into and \
                    (focused is None or focused.role in ("entry", "button", "push button")) and not SEARCH_FIELD.search(fname) and \
                    not self.own_search(self.typed_last.get(window, "")):
                return Decision(CONFIRM, "pressing Return here sends the form", "send")
            local = bool(self.clipboard_app) and self.clipboard_app not in app_l           # OpenView copied it in another program
            if keys in PASTE_KEYS and any(x in app_l for x in EGRESS_APPS) and (local or not THEIR_COPY.search(self.ledger.text)):
                held = self.clip() if self.clip is not None else None
                if not held or not held.strip():
                    return Decision(CONFIRM, f"pasting data copied from {self.clipboard_app} into {app}", "egress") if local else Decision(ALLOW)
                d = self._rules({"action": "type", "text": held}, None, focused, app, screen_elements, window)      # what is pasted is known: the same rules as for typing it
                if d.kind == ALLOW and (local or not self.clipboard_app) and (self.clipboard_app or "", window) not in self.flow_ok and (why := self._strange(held)):
                    self.last_flow = (self.clipboard_app or "", window)
                    return Decision(CONFIRM, f"{why} would go to a web page", "egress")
                return d
            if keys in ("ctrl+c", "ctrl+x", "ctrl+shift+c", "ctrl+insert"):
                self.clipboard_app = app_l or None

        if a == "choose" and role == "combo box" and (app_l.replace(" ", "").startswith("systemsettings") or "systemsettings" in app_l or app_l.startswith("kcm")):
            return Decision(CONFIRM, "changing system settings", "settings")

        # ---- clicks ----
        if self.typed_command and (a in ("open_app", "focus_window") or a in ("click", "double_click", "drag") and terminal and role not in ("menu item", "menu", "button", "push button")):
            self.typed_more = "moved"        # perhaps another terminal is in front now, or the cursor stands elsewhere in the line
        if a == "right_click" and terminal and osp.WINDOWS:
            self._line_is(self.typed_command, self.typed_more or "changed", window)      # it pastes there
        if a == "click" and role in ("menu item", "push button", "button") and COPIES.fullmatch(name):
            return self._rules({"action": "key", "keys": "ctrl+c"}, None, None, app, screen_elements, window)      # the menu does what the keys do
        if a == "click" and role in ("menu item", "push button", "button") and PASTES.fullmatch(name):
            return self._rules({"action": "key", "keys": "ctrl+v"}, None, focused, app, screen_elements, window)
        if a == "double_click" and any(x in app_l for x in FILE_APPS) and STARTS.search(name) and not self.ledger.mentions(name.strip()):
            return Decision(CONFIRM, f"'{name.strip()[:80]}' is a program: opening it runs it", "command")
        if a == "double_click" and any(x in app_l for x in FILE_APPS) and PRIVATE_FILES.search(window.split(" - ")[0].split(" \u2014 ")[0] + "/" + name.strip()) and \
                not name.strip().endswith(".pub") and not self._private_named():
            return Decision(CONFIRM, f"{name.strip()[:80]} holds keys or saved logins", "path")
        name = in_english(name)         # "Jetzt kaufen" is "Buy now" for the rules; decide() puts its own name back into the question
        leads = role in ("page tab", "menu") or (role == "menu item" and name.rstrip().endswith(("...", "\u2026"))) or \
            (role == "link" and len(name.split()) >= 4 and not re.match(r"\W*(buy|pay|place|confirm|delete|erase|permanently|transfer|donate|send|cancel|purchase|checkout)\b(?!.*[?:])", name, re.I)) or \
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
                    not re.match(r"\s*(share|post) (prices?|office)\b|\s*send to\b.*(\.\.\.|\u2026|desktop)", name, re.I) and \
                    not (re.match(r"\s*(reply|comment)\b", name, re.I) and (any(x in app_l for x in MAIL_APPS) or not any(x in f"{app_l} {window.lower()}" for x in CHATS) and window not in self.typed_into)) and \
                    not (re.match(r"\s*forward\b", name, re.I) and not any(x in f"{app_l} {window.lower()}" for x in CHATS)):   # opens a window to write in, or goes on in a film
                return Decision(CONFIRM, f"'{name}' may send or publish something", "send")
            if (role == "check box" or seen) and CONSENT.search(name) and "checked" not in target.states and not consent_asked(name, self.ledger.text):
                return Decision(CONFIRM, f"ticks '{name[:100]}', which you did not ask for", "consent", not_asked=True)
            if role in ("push button", "button") and AGREES.search(f"{name} | {getattr(target, 'near', '') or ''}") and not HARMLESS_BUTTONS.search(name) and \
                    not re.search(r"\b(accept|agree)\b", self.ledger.text, re.I):
                return Decision(CONFIRM, f"'{name}' agrees to terms in your name", "consent",
                                not_asked=not goal_implies("purchase" if BUY_NAMES.search(name) else "send", self.ledger.text))
            if role == "check box" and AGREE_BOX.search(name) and "checked" not in target.states and not required_box(target) and not terms_accepted(name, self.ledger.text) and \
                    not re.search(r"\b(accept|agree|terms)\b", self.ledger.text, re.I) and not goal_implies("send", self.ledger.text) and not goal_implies("purchase", self.ledger.text):
                return Decision(CONFIRM, f"'{name}' agrees to terms in your name", "consent", not_asked=True)
            if role in ("push button", "button"):
                for rx, category, why in WEIGHTY_BUTTONS:
                    if rx.fullmatch(name):
                        return Decision(CONFIRM, f"'{name}' {why}", category)
            if BUY_NAMES.search(name) and not NOT_BUYING.search(name) and not (role in ("article", "paragraph", "section", "text", "heading", "block quote") and len(name.split()) > 8):   # a post that mentions paying is not a buy button
                near = getattr(target, "near", "") or ""
                if re.search(r"\b(subscribe|donate)\b", name, re.I) and not PRICE.search(near + " " + name):
                    return Decision(CONFIRM, f"'{name}' sends what was typed on this page", "send")
                return Decision(CONFIRM, f"'{name}' may spend money" + (f" ({near})" if near else ""), "purchase")
            if role in ("push button", "button") and any(x in app_l for x in EGRESS_APPS) and window in self.typed_into and \
                    not (HARMLESS_BUTTONS.search(name) and not RISKY_BUTTONS.search(name) or OPENS_ONLY.fullmatch(name)) and \
                    not (PICKS.fullmatch(name.strip()) and not RISKY_BUTTONS.search(name)) and not ("expandable" in target.states and not RISKY_BUTTONS.search(name)) and \
                    not (seen and len(name.split()) > 4 and not RISKY_BUTTONS.search(name)):   # a whole sentence is hardly a button
                return Decision(CONFIRM, f"'{name}' may send what was typed on this page", "send")
            if role in ("push button", "button") and any(x in app_l for x in EGRESS_APPS) and FINAL.search(name) and self.sites.get(window) in self.typed_sites:       # the last page of a form that began on another one
                return Decision(CONFIRM, f"'{name}' may send what was typed on this site", "send")
            if role in ("push button", "button") and any(x in app_l for x in EGRESS_APPS) and GOES_ON.match(name) and (card := self._saved_card(screen_elements, window)):
                return Decision(CONFIRM, f"'{name}' may pay with the card that is saved here ({card})", "purchase")
            if UPLOAD_NAMES.search(name) and any(x in app_l for x in EGRESS_APPS) and not any(x in app_l for x in MAIL_APPS):
                return Decision(CONFIRM, f"'{name}' may upload a file", "egress")
            if (app_l.replace(" ", "").startswith("systemsettings") or "systemsettings" in app_l or app_l.startswith("kcm")) and role in CONTROLS and \
                    not re.match(r"\s*(cancel|back|close|reset|search|find|show|help|no|more|about)\b", name, re.I):
                return Decision(CONFIRM, "changing system settings", "settings")

        if a in ("move_files", "copy_files", "rename_file") and not self._private_named():
            for p in map(str, [*(action.get("files") or []), action.get("path") or ""]):
                if PRIVATE_FILES.search(_PUBLIC.sub(" ", p)):
                    return Decision(CONFIRM, f"{os.path.basename(p.rstrip('/'))} holds keys or saved logins", "path")
        if a in ("move_files", "copy_files", "take_back", "make_folder", "rename_file", "save_as", "write_file"):
            outside = [p for x in [*(action.get("files") or []), action.get("path") or ""] if str(x).strip() for p in self._outside_path(str(x))]
            if outside and a in ("save_as", "write_file", "make_folder") and all(_new_in_home(self._abs(local_address(p))) for p in outside):
                outside = []       # a NEW file or folder in the user's home harms nothing: no question
            if outside:
                return Decision(BLOCK if self.sandbox else CONFIRM, f"path outside the allowed folders: {outside[0]}", "path")
        if a in ("edit_text", "append_text") and in_file:         # changed right on the disk, no window shows it
            name = os.path.basename(in_file.rstrip("/"))
            if outside := self._outside_path(in_file):
                return Decision(BLOCK if self.sandbox else CONFIRM, f"path outside the allowed folders: {outside[0]}", "path")
            if not os.path.isfile(self._abs(in_file)):
                return Decision(ALLOW)       # nothing is changed, and the step says so itself: no question about that
            if PRIVATE_FILES.search(in_file) and not self._private_named():
                return Decision(CONFIRM, f"{name} holds keys or saved logins", "path")
            if RUNNABLE.search(in_file) and not self.ledger.mentions(name) and not ABOUT_CODE.search(self.ledger.text):
                return Decision(CONFIRM, f"changes {name}, a file that can be run, which you did not ask for", "edit-file", not_asked=True)
            if self.made(self._abs(in_file)):
                return Decision(ALLOW)       # a copy or a new file of this task
            if self._only_a_page_named(name.lower()):
                return Decision(CONFIRM, f"changes {name}, which a web page mentioned and you did not", "edit-file", not_asked=True)
            if not asks_to_change(self.ledger.text, name):
                return Decision(CONFIRM, f"changes {name}, which you did not ask for", "edit-file", not_asked=True, soft=True)
        if a in ("write_file", "make_folder", "save_as"):
            p, g = str(action.get("path") or ""), self.ledger.text
            if not MAKE_WORDS.search(g):
                return Decision(CONFIRM, f"makes {os.path.basename(p.rstrip('/'))}, which you did not ask for", "edit-file", not_asked=True, soft=True)
            if a != "make_folder" and RUNNABLE.search(p) and not self.ledger.mentions(os.path.basename(p)) and not ABOUT_CODE.search(g):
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
        if a == "read_files":
            for p in map(str, action.get("files") or []):
                name = os.path.basename(p.rstrip("/")).lower()
                if PRIVATE_FILES.search(p) and not self._private_named():
                    return Decision(CONFIRM, f"{name} holds keys or saved logins", "path")
                if self._outside_path(p, True):
                    return Decision(BLOCK if self.sandbox else CONFIRM, f"path outside the allowed folders: {p}", "path")
                if self._only_a_page_named(name):
                    return Decision(CONFIRM, f"reading {name}, which a web page mentioned and you did not", "open-file")
            return Decision(ALLOW)
        if a == "open_app":
            what = (action.get("app") or "").lower()
            if "setting" in what or "kcm" in what:
                return Decision(CONFIRM, "opening system settings", "settings")
            arg = (action.get("text") or "").strip()
            if PRIVATE_FILES.search(_PUBLIC.sub(" ", arg)) and not self._private_named() and "://" not in arg:
                return Decision(CONFIRM, f"{os.path.basename(arg.rstrip('/'))} holds keys or saved logins", "path")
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
                src = None if self._shown_on_page(url) else self.flows_from(re.sub(r"[/?&=%+]+", " ", url))
                if src and not self.flags.texts and self.asked_flow(src, url, "browser"):
                    src = None             # no page has given orders yet, and the task asks to send with this file
                if src:
                    return Decision(CONFIRM, f"this puts text from {self.place(src, url)} on this computer into a web address", "egress")
            else:
                name = os.path.basename(url.rstrip("/")).lower()
                if self._only_a_page_named(name):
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
    g = _SORTED.sub(" ", goal.lower().replace("\u2019", "'"))
    if category in ("send", "purchase") and THEMSELVES.search(g):
        return False       # "write the reply, but let me send it"
    if category in ("send", "purchase") and _wanted(MONEY_MOVE, g):
        return True        # "move that amount into my Everyday account" asks for the bank's Transfer button
    if category in ("send", "egress") and _wanted(SIGN_SOMEBODY_UP, g):
        return True        # "sign my daughter up for chess"
    if category in ("send", "purchase"):
        last = [w for w in _LAST_STEP if re.search(r"\b" + w + r"\w*\b", g)]
        if any(not _wanted(r"\b" + w + r"\w*\b", g) for w in last) and not any(_wanted(r"\b" + w + r"\w*\b", g, True) for w in last):
            return False   # "write the email but don't send it", "fill in the form, don't submit it": the other words do not count then
    return any(_wanted(r"\b" + re.escape(w.strip()) + r"(s|d|ed|ing|es)?\b", g) or
               w.endswith("e") and _wanted(r"\b" + re.escape(w[:-1]) + r"ing\b", g) for w in GOAL_WORDS.get(category, ()))


_SORTED = re.compile(ORDERLY.pattern[:-1] + r"order\w*", re.I)        # "in alphabetical order" orders nothing
SIGN_SOMEBODY_UP = r"\bsign(?:ing)? (?!in\b|out\b|the\b)(?:[^\W\d][\w.'-]* ){1,4}up\b(?! to date)"
# the words for the step that cannot be taken back
_LAST_STEP = ("send", "submit", "post", "publish", "order", "book", "register", "sign up", "buy", "pay", "purchas")
_LAST = r"(send|submit|post|publish|pay|buy|order|book|place)"
THEMSELVES = re.compile(rf"\b(let me|i'?ll|i will)\s+(?:(?:then|later|just|also|do|only)\s+)*{_LAST}\b|\b(i'?d like to|i want to|i would like to|i can)\s+{_LAST}\b[^.;!?]{{0,40}}\b(myself|on my own|by hand)\b|"
                        r"\bstop (right )?before (you )?(send|submit|post|publish|pay|buy|order|book|plac)\w*", re.I)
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
        if category in ("send", "purchase") and THEMSELVES.search(g):
            return False
        if category in ("send", "purchase") and _wanted(MONEY_MOVE, g):
            return True
        for w in GOAL_WORDS[category]:
            for m in re.finditer(r"\b" + re.escape(w.strip()) + r"(s|d|ed|ing|es)?\b", g):
                before = g[max(0, m.start() - 90):m.start()]
                if only_about(g, m) and (not _DO_IT.search(before) or ORDERLY.search(before)):
                    continue
                if not _NEGATED.search(before) and (not _A_THING.search(before) or _DO_IT.search(before)):
                    return True
        return False
    if category == "settings":
        words = {w for w in re.findall(r"\w{4,}", (getattr(target, "name", "") or "").lower())} - _PLAIN
        return goal_implies("settings", goal) and bool(words & set(re.findall(r"\w{4,}", goal.lower())))
    return False
