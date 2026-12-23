"""Stage 0 of the Mac version: what does this Mac let a program do? Prints one line per question. usage: python tests/mac_probe.py [FOLDER for pictures]
Meant for a test machine: it opens TextEdit and Chrome, types into a new document and clicks."""
import ctypes
import os
import subprocess
import sys
import tempfile
import threading
import time
import traceback

OUT = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp()
os.makedirs(OUT, exist_ok=True)
LINES = []


def say(name, value):
    LINES.append(f"{name}: {value}")
    print(LINES[-1], flush=True)


def ask(name):
    def run(f):
        t = time.time()
        try:
            say(name, f"{f()} ({time.time() - t:.2f} s)")
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            say(name, f"FAILED {type(e).__name__}: {str(e)[:200]}")
    return run


import AppKit as AK  # noqa: E402
import ApplicationServices as AX  # noqa: E402
import Quartz as Q  # noqa: E402

say("macOS", subprocess.run(["sw_vers", "-productVersion"], capture_output=True, text=True).stdout.strip() + " " + os.uname().machine)
say("python", sys.version.split()[0] + " " + sys.executable)
app = AK.NSApplication.sharedApplication()
app.setActivationPolicy_(AK.NSApplicationActivationPolicyAccessory)


def pump(s):
    AK.NSRunLoop.currentRunLoop().runUntilDate_(AK.NSDate.dateWithTimeIntervalSinceNow_(s))


@ask("accessibility allowed")
def _():
    return AX.AXIsProcessTrusted()


@ask("screen recording allowed")
def _():
    return Q.CGPreflightScreenCaptureAccess()


@ask("listening to input allowed")
def _():
    return Q.CGPreflightListenEventAccess(), Q.CGPreflightPostEventAccess()


@ask("screens (points, scale)")
def _():
    return [(tuple(map(int, (s.frame().size.width, s.frame().size.height))), s.backingScaleFactor()) for s in AK.NSScreen.screens()]


def val(el, name):
    err, v = AX.AXUIElementCopyAttributeValue(el, name, None)
    return v if err == 0 else None


def tree(el, depth=0, out=None):
    out = [] if out is None else out
    if depth > 40 or len(out) > 3000:
        return out
    out.append((el, val(el, "AXRole"), val(el, "AXTitle") or val(el, "AXDescription") or ""))
    for c in val(el, "AXChildren") or []:
        tree(c, depth + 1, out)
    return out


def pid_of(bundle):
    for _ in range(60):
        r = AK.NSRunningApplication.runningApplicationsWithBundleIdentifier_(bundle)
        if r and r[0].isFinishedLaunching():
            return r[0].processIdentifier()
        pump(0.25)
    raise RuntimeError(bundle + " did not start")


def box(el):
    p, s = val(el, "AXPosition"), val(el, "AXSize")
    p, s = AX.AXValueGetValue(p, AX.kAXValueCGPointType, None)[1], AX.AXValueGetValue(s, AX.kAXValueCGSizeType, None)[1]
    return p.x, p.y, s.width, s.height


def click(x, y):
    for kind in (Q.kCGEventMouseMoved, Q.kCGEventLeftMouseDown, Q.kCGEventLeftMouseUp):
        Q.CGEventPost(Q.kCGHIDEventTap, Q.CGEventCreateMouseEvent(None, kind, (x, y), Q.kCGMouseButtonLeft))
        time.sleep(0.03)


def typed(text):
    for ch in text:
        for down in (True, False):
            e = Q.CGEventCreateKeyboardEvent(None, 0, down)
            Q.CGEventKeyboardSetUnicodeString(e, len(ch), ch)
            Q.CGEventPost(Q.kCGHIDEventTap, e)
        time.sleep(0.01)


note = os.path.join(tempfile.mkdtemp(), "probe.txt")
open(note, "w").write("first line\n")
STATE = {}


@ask("TextEdit read")
def _():
    subprocess.run(["open", "-a", "TextEdit", note], check=True)
    STATE["te"] = pid = pid_of("com.apple.TextEdit")
    pump(3)
    a = AX.AXUIElementCreateApplication(pid)
    wins = val(a, "AXWindows") or []
    els = tree(wins[0]) if wins else []
    STATE["area"] = next((e for e, r, _ in els if r == "AXTextArea"), None)
    return len(wins), "windows", len(els), "elements", sorted({r for _, r, _ in els})[:12], repr(val(STATE["area"], "AXValue")) if STATE["area"] else None


@ask("click and type into TextEdit")
def _():
    x, y, w, h = box(STATE["area"])
    click(x + w / 2, y + h / 2)
    pump(0.5)
    typed("Zürich – café 3")
    pump(1)
    return repr(val(STATE["area"], "AXValue"))


@ask("front program")
def _():
    return AK.NSWorkspace.sharedWorkspace().frontmostApplication().localizedName()


@ask("panel without focus")
def _():
    p = AK.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(AK.NSMakeRect(200, 500, 300, 60),
        AK.NSWindowStyleMaskBorderless | AK.NSWindowStyleMaskNonactivatingPanel, AK.NSBackingStoreBuffered, False)
    p.setLevel_(AK.NSStatusWindowLevel)
    p.setBackgroundColor_(AK.NSColor.redColor())
    p.setHidesOnDeactivate_(False)
    p.orderFrontRegardless()
    STATE["panel"] = p
    pump(0.7)
    h = AK.NSScreen.screens()[0].frame().size.height
    click(350, h - 530)
    pump(0.5)
    return "in front stays", AK.NSWorkspace.sharedWorkspace().frontmostApplication().localizedName(), "panel shown", bool(p.isVisible())


@ask("windows listed")
def _():
    ws = Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionOnScreenOnly | Q.kCGWindowListExcludeDesktopElements, 0)
    return [(w.get("kCGWindowOwnerName"), str(w.get("kCGWindowName"))[:20], w.get("kCGWindowLayer")) for w in ws][:12]


def save(img, name):
    d = AK.NSBitmapImageRep.alloc().initWithCGImage_(img).representationUsingType_properties_(AK.NSBitmapImageFileTypePNG, {})
    d.writeToFile_atomically_(os.path.join(OUT, name), True)


def shot(leave_out, name):
    import ScreenCaptureKit as SC
    got, done = {}, threading.Event()

    def content(c, err):
        got.update(c=c, err=err)
        done.set()
    SC.SCShareableContent.getShareableContentWithCompletionHandler_(content)
    if not done.wait(15):
        raise RuntimeError("no answer about the screen's contents")
    if got["c"] is None:
        raise RuntimeError(str(got["err"]))
    out = [w for w in got["c"].windows() if w.owningApplication() and w.owningApplication().processID() in leave_out]
    f = SC.SCContentFilter.alloc().initWithDisplay_excludingWindows_(got["c"].displays()[0], out)
    conf = SC.SCStreamConfiguration.alloc().init()
    k = AK.NSScreen.screens()[0].backingScaleFactor()
    conf.setWidth_(int(got["c"].displays()[0].width() * k))
    conf.setHeight_(int(got["c"].displays()[0].height() * k))
    done.clear()

    def picture(img, err):
        got.update(img=img, err=err)
        done.set()
    t = time.time()
    SC.SCScreenshotManager.captureImageWithFilter_configuration_completionHandler_(f, conf, picture)
    if not done.wait(15) or got.get("img") is None:
        raise RuntimeError(str(got.get("err")))
    t = time.time() - t
    save(got["img"], name)
    return f"{Q.CGImageGetWidth(got['img'])}x{Q.CGImageGetHeight(got['img'])} in {t:.3f} s, {len(out)} windows left out"


ask("picture of the screen")(lambda: shot((), "screen.png"))
ask("picture without TextEdit")(lambda: shot((STATE.get("te"),), "without-textedit.png"))


@ask("Chrome read")
def _():
    page = os.path.join(tempfile.mkdtemp(), "p.html")
    open(page, "w").write("<title>Probe</title><h1>Hello</h1><button onclick=\"document.title='pressed'\">Get tickets</button><input aria-label='Name'>"
                          "<select aria-label='Size'><option>Small<option>Large</select>")
    prof = tempfile.mkdtemp()
    subprocess.Popen(["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", f"--user-data-dir={prof}", "--no-first-run", "--no-default-browser-check", "--disable-extensions",
                      "file://" + page], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pid = pid_of("com.google.Chrome")
    pump(4)
    a = AX.AXUIElementCreateApplication(pid)
    before = len(tree(a))
    err = AX.AXUIElementSetAttributeValue(a, "AXEnhancedUserInterface", True)
    err2 = AX.AXUIElementSetAttributeValue(a, "AXManualAccessibility", True)
    pump(2)
    els = tree(a)
    b = next((e for e, r, t in els if r == "AXButton" and t == "Get tickets"), None)
    res = [before, "elements, after the switch", len(els), "codes", err, err2, "button", bool(b)]
    if b is not None:
        x, y, w, h = box(b)
        click(x + w / 2, y + h / 2)
        pump(1)
        res += [str(val(w_, "AXTitle"))[:40] for w_ in val(a, "AXWindows") or []]
    return res


ask("picture with Chrome")(lambda: shot((), "chrome.png"))


@ask("cheap copy of a file (clonefile)")
def _():
    lib = ctypes.CDLL(None, use_errno=True)
    a = os.path.join(tempfile.mkdtemp(), "a")
    with open(a, "wb") as f:
        f.write(os.urandom(50_000_000))
    t = time.time()
    r = lib.clonefile(a.encode(), (a + "2").encode(), 0)
    return r, f"{(time.time() - t) * 1000:.1f} ms for 50 MB", os.path.getsize(a + "2")


@ask("event tap")
def _():
    seen = []
    tap = Q.CGEventTapCreate(Q.kCGSessionEventTap, Q.kCGHeadInsertEventTap, Q.kCGEventTapOptionListenOnly, Q.CGEventMaskBit(Q.kCGEventKeyDown) | Q.CGEventMaskBit(Q.kCGEventMouseMoved),
                             lambda p, t, e, r: (seen.append((t, Q.CGEventGetIntegerValueField(e, Q.kCGEventSourceUnixProcessID) == os.getpid())), e)[1], None)
    if tap is None:
        return "refused"
    Q.CFRunLoopAddSource(Q.CFRunLoopGetCurrent(), Q.CFMachPortCreateRunLoopSource(None, tap, 0), Q.kCFRunLoopCommonModes)
    typed("a")
    pump(0.5)
    return "saw", seen[:4], "(kind, from this program)"


with open(os.path.join(OUT, "probe.txt"), "w") as f:
    f.write("\n".join(LINES))
if os.environ.get("GITHUB_ACTIONS"):
    print("::notice title=mac probe::" + "%0A".join(x.replace("%", "%25") for x in LINES))
