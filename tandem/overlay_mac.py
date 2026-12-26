"""The island on the Mac: the same messages, look and buttons as overlay.py (Linux) and overlay_tk.py (Windows).

island_art.py draws it (numpy + Pillow); here it is shown in a panel that never takes the keyboard and never becomes the program in front.
Clicks go through where it is transparent. A second, empty window over the whole screen, which no click ever hits, carries the marks, the
ring around a target and the line around the screen. The model does not see either: backends/mac.py leaves them out of its pictures.
See overlay.py for the messages."""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time

import AppKit as AK
import objc
import Quartz as Q

from . import draw
from .mac_lazy import guard
from .overlay import LOOK, colours, frame_level, load_pos, rgb, save_pos, theme_now

guard()

AIM_LIFE = 2.2                   # seconds the ring stays after a step
EVERYWHERE = AK.NSWindowCollectionBehaviorCanJoinAllSpaces | AK.NSWindowCollectionBehaviorFullScreenAuxiliary | AK.NSWindowCollectionBehaviorStationary | AK.NSWindowCollectionBehaviorIgnoresCycle
BUTTONS = ("yes", "no", "stop", "undo", "changes", "mic", "type", "gear", "close")


def out(d):
    sys.stdout.write(json.dumps(d) + "\n")
    sys.stdout.flush()


def screen():
    """The one with the menu bar."""
    return AK.NSScreen.screens()[0]


def flip(x, y, w, h):
    """From the top left, as everywhere in OpenView, to the Mac's bottom left."""
    return AK.NSMakeRect(x, screen().frame().size.height - y - h, w, h)


def work_area() -> tuple[int, int, int, int]:
    f, H = screen().visibleFrame(), screen().frame().size.height
    return int(f.origin.x), int(H - f.origin.y - f.size.height), int(f.size.width), int(f.size.height)


def pointer() -> tuple[float, float]:
    p = AK.NSEvent.mouseLocation()
    return p.x, screen().frame().size.height - p.y


def wishes() -> dict:
    ws = AK.NSWorkspace.sharedWorkspace()
    look = AK.NSApp.effectiveAppearance().bestMatchFromAppearancesWithNames_([AK.NSAppearanceNameAqua, AK.NSAppearanceNameDarkAqua])
    return {"light": look == AK.NSAppearanceNameAqua, "more": bool(ws.accessibilityDisplayShouldIncreaseContrast()), "still": bool(ws.accessibilityDisplayShouldReduceMotion())}


def colour(c: str, alpha: float = 1.0):
    return AK.NSColor.colorWithSRGBRed_green_blue_alpha_(*rgb(c), alpha)


class Panel(AK.NSPanel):
    takes_keys = False

    def canBecomeKeyWindow(self):
        return self.takes_keys

    def canBecomeMainWindow(self):
        return False


def panel(title: str, through: bool = False):
    p = Panel.alloc().initWithContentRect_styleMask_backing_defer_(AK.NSMakeRect(0, 0, 1, 1), AK.NSWindowStyleMaskBorderless | AK.NSWindowStyleMaskNonactivatingPanel, AK.NSBackingStoreBuffered, False)
    p.setTitle_(title)
    p.setLevel_(AK.NSStatusWindowLevel)
    p.setOpaque_(False)
    p.setBackgroundColor_(AK.NSColor.clearColor())
    p.setHasShadow_(False)
    p.setHidesOnDeactivate_(False)
    p.setReleasedWhenClosed_(False)
    p.setCollectionBehavior_(EVERYWHERE)
    if through:
        p.setIgnoresMouseEvents_(True)
    return p


class IslandView(AK.NSView):
    isl = None

    def isFlipped(self):
        return True

    def acceptsFirstMouse_(self, e):
        return True

    def updateTrackingAreas(self):
        for a in list(self.trackingAreas()):
            self.removeTrackingArea_(a)
        self.addTrackingArea_(AK.NSTrackingArea.alloc().initWithRect_options_owner_userInfo_(
            self.bounds(), AK.NSTrackingMouseEnteredAndExited | AK.NSTrackingMouseMoved | AK.NSTrackingActiveAlways | AK.NSTrackingInVisibleRect, self, None))
        objc.super(IslandView, self).updateTrackingAreas()

    @objc.python_method
    def _at(self, e):
        p = self.convertPoint_fromView_(e.locationInWindow(), None)
        return p.x, p.y

    def mouseEntered_(self, e):
        self.isl.over(self._at(e))

    def mouseMoved_(self, e):
        self.isl.over(self._at(e))

    def mouseExited_(self, e):
        self.isl.over(None)

    def mouseDown_(self, e):
        if os.environ.get("TANDEM_DEBUG"):
            print("down", self._at(e), e.clickCount(), self.isl.hit(self._at(e)), file=sys.stderr, flush=True)
        self.isl.down(self._at(e), e.clickCount())

    def mouseDragged_(self, e):
        self.isl.dragged()

    def mouseUp_(self, e):
        if os.environ.get("TANDEM_DEBUG"):
            print("up", self._at(e), self.isl._down, pointer(), file=sys.stderr, flush=True)
        self.isl.up(self._at(e))

    def rightMouseDown_(self, e):
        self.isl.on_menu(*pointer())


class Island:
    """Drawn again only when something moves or changes. Places are in points; the picture has the pixels of the screen."""

    def __init__(self, on_click, on_menu, on_moved):
        from .island_art import IslandArt, Shown
        self.z = float(screen().backingScaleFactor())
        self.art, self.m = IslandArt(self.z), Shown()
        self.choice, self.wishes = theme_now(), wishes()
        self.pointer, self.pointer_t, self.dirty = None, 0.0, True
        self.on_click, self.on_menu, self.on_moved = on_click, on_menu, on_moved
        self.pos = load_pos()            # {"cx": middle, "top": top}, or None: the top middle
        self.away = None                 # "top" or "bottom" while it is out of the way of a click of the agent
        self.size, self.layout, self.visible, self._down = (1, 1), {}, True, None
        self.win = panel("OpenView panel")
        self.view = IslandView.alloc().initWithFrame_(AK.NSMakeRect(0, 0, 1, 1))
        self.view.isl = self
        self.view.setWantsLayer_(True)
        self.view.layer().setMagnificationFilter_(Q.kCAFilterNearest)
        self.win.setContentView_(self.view)
        self.render()
        self.win.orderFrontRegardless()

    @property
    def theme(self) -> str:
        return self.choice if self.choice in LOOK else "light" if self.wishes["light"] else "dark"

    def box(self):
        W, H = self.size
        ax, ay, aw, ah = work_area()
        if self.away or self.pos is None:
            return ax + (aw - W) // 2, ay + ah - H if self.away == "bottom" else ay, W, H
        cx = min(max(self.pos["cx"], ax + W // 2), ax + aw - W + W // 2)
        return cx - W // 2, min(max(self.pos["top"], ay), ay + ah - H), W, H

    def render(self):
        self.dirty = False
        z, p = self.z, self.pointer
        bgra, layout = self.art.frame(self.m, self.theme, self.wishes["more"], self.wishes["still"], (p[0] * z, p[1] * z) if p else None)
        h, w = bgra.shape[:2]
        img = Q.CGImageCreate(w, h, 8, 32, w * 4, Q.CGColorSpaceCreateWithName(Q.kCGColorSpaceSRGB), Q.kCGImageAlphaPremultipliedFirst | Q.kCGBitmapByteOrder32Little,
                              Q.CGDataProviderCreateWithCFData(AK.NSData.dataWithBytes_length_(bgra.tobytes(), w * h * 4)), None, False, Q.kCGRenderingIntentDefault)
        self.size = (round(w / z), round(h / z))
        Q.CATransaction.begin()
        Q.CATransaction.setDisableActions_(True)
        self.view.layer().setContentsScale_(z)
        self.view.layer().setContents_(img)
        Q.CATransaction.commit()
        self.win.setFrame_display_(flip(*self.box()), True)
        self.layout = {k: [round(n / z) for n in v] if isinstance(v, list) else v for k, v in layout.items()}

    def show(self, on: bool):
        self.visible = on
        self.win.orderFrontRegardless() if on else self.win.orderOut_(None)

    # ---------- the hand ----------
    def hit(self, p):
        return next((n for n in BUTTONS if p and (b := self.layout.get(n)) and b[0] <= p[0] <= b[0] + b[2] and b[1] <= p[1] <= b[1] + b[3]), None)

    def over(self, p):
        if (self.pointer is None) != (p is None):
            self.pointer_t = time.time()
        self.dirty |= self.hit(self.pointer) != self.hit(p) or p is None
        self.pointer = p

    def down(self, p, count):
        if count == 2 and self.hit(p) is None:
            self.pos = self.away = self._down = None
            save_pos(None)
            self.render()
            self.on_moved(None)
            return
        x, y, _, _ = self.box()
        self._down = {"button": self.hit(p), "at": pointer(), "box": (x, y), "moved": False}

    def dragged(self):
        d = self._down
        if d is None or d["button"] is not None:
            return
        (sx, sy), (px, py) = d["at"], pointer()
        if d["moved"] or abs(px - sx) + abs(py - sy) > 5:
            d["moved"], self.away = True, None
            self.pos = {"cx": round(d["box"][0] + px - sx + self.size[0] // 2), "top": round(d["box"][1] + py - sy)}
            self.win.setFrame_display_(flip(*self.box()), True)

    def up(self, p):
        d, self._down = self._down, None
        if d is None:
            return
        if d["moved"]:
            save_pos(self.pos)
            self.on_moved(self.pos)
        elif d["button"] and d["button"] == self.hit(p):
            self.on_click(d["button"])


def words(size: float, bold: bool, ink=None) -> dict:
    return {AK.NSFontAttributeName: AK.NSFont.systemFontOfSize_weight_(size, AK.NSFontWeightSemibold if bold else AK.NSFontWeightRegular),
            **({AK.NSForegroundColorAttributeName: ink} if ink is not None else {})}


def measure(text: str, size: float = 14) -> tuple[float, float]:
    s = AK.NSString.stringWithString_(text).sizeWithAttributes_(words(size, True))
    return s.width, s.height


def write(text: str, x: float, y: float, size: float, ink, middle: bool = False):
    if middle:
        w, h = measure(text, size)
        x, y = x - w / 2, y - h / 2
    AK.NSString.stringWithString_(text).drawAtPoint_withAttributes_((x, y), words(size, True, ink))


class BoardView(AK.NSView):
    """Drawings over the whole screen."""
    board = None
    island = None

    def isFlipped(self):
        return True

    def drawRect_(self, _):
        SW, SH = self.bounds().size.width, self.bounds().size.height
        b, isl = self.board, self.island

        def line(path, c, wide):
            c.setStroke()
            path.setLineWidth_(wide)
            path.setLineCapStyle_(AK.NSLineCapStyleRound)
            path.stroke()
        box = AK.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_
        rect = AK.NSMakeRect
        if b["frame"]:           # a thin still line around the screen: OpenView has the mouse
            line(AK.NSBezierPath.bezierPathWithRect_(rect(1.5, 1.5, SW - 3, SH - 3)), colour(LOOK["dark"]["act"]), 3)
            line(AK.NSBezierPath.bezierPathWithRect_(rect(3.5, 3.5, SW - 7, SH - 7)), colour("#0d0f14"), 1)
        if a := b["aim"]:        # the ring around the thing OpenView acts on, or asks about, and beside it what it does there
            (x, y, w, h), look, pad = a["box"], colours(isl.theme, isl.wishes["more"]), 5
            for wide, c in ((5, "#0d0f14"), (2, LOOK["dark"]["ask" if a["hold"] else "act"])):      # dark on both sides of the bright line
                line(box(rect(x - pad, y - pad, w + 2 * pad, h + 2 * pad), 9, 9), colour(c), wide)
            tw, th = measure(a["label"], 12)
            lw, lh = tw + 24, th + 12
            gx = x + w + 12 if x + w + 12 + lw < SW - 8 else x - 12 - lw
            gx, gy = max(8, min(SW - lw - 8, gx)), max(8, min(SH - lh - 8, y + h / 2 - lh / 2))
            tag = box(rect(gx, gy, lw, lh), 8, 8)
            colour(look["body"]).setFill()
            tag.fill()
            line(tag, colour(look["line"]), 1)
            write(a["label"], gx + lw / 2, gy + lh / 2, 12, colour(look["text"]), True)
        for s in draw.layout(b["marks"], SW, SH, measure, avoid=[isl.box()]):
            kind, c = s[0], colour(s[-1])
            if kind == "ellipse":
                line(AK.NSBezierPath.bezierPathWithOvalInRect_(rect(*s[1:5])), c, 4)
            elif kind == "rect":
                line(box(rect(*s[1:5]), 6, 6), c, 4)
            elif kind in ("line", "arrow"):
                p = AK.NSBezierPath.bezierPath()
                p.moveToPoint_(s[1:3])
                p.lineToPoint_(s[3:5])
                if kind == "arrow":
                    for q in draw.head(*s[1:5]):
                        p.moveToPoint_(q)
                        p.lineToPoint_(s[3:5])
                line(p, c, 4)
            elif kind == "bubble":
                _, x, y, w, h, lines, _c = s
                p = box(rect(x, y, w, h), 8, 8)
                colour("#16181d").setFill()
                p.fill()
                line(p, c, 2)
                for i, t in enumerate(lines):
                    write(t, x + 12, y + 9 + i * measure("Ag")[1], 14, AK.NSColor.whiteColor())
            elif kind == "badge":
                c.setFill()
                AK.NSBezierPath.bezierPathWithOvalInRect_(rect(s[1] - 13, s[2] - 13, 26, 26)).fill()
                write(str(s[3]), s[1], s[2], 14, AK.NSColor.whiteColor(), True)
            elif kind == "tag":        # show numbers: a small numbered tag at the top left of a control
                w = max(18, measure(str(s[3]), 12)[0] + 10)
                p = box(rect(s[1], s[2], w, 18), 4, 4)
                colour("#121418").setFill()
                p.fill()
                line(p, c, 1)
                write(str(s[3]), s[1] + w / 2, s[2] + 9, 12, AK.NSColor.whiteColor(), True)


class App(AK.NSObject):
    """Everything between the messages and the two windows."""

    def begin(self):
        self.confirm, self.menu, self.tick, self.mtime, self.told, self.typer, self.forced = None, None, 0, None, None, None, {}
        self.inbox: queue.Queue = queue.Queue()
        self.board = {"marks": [], "aim": None, "frame": False}
        self.isl = Island(self.clicked, self.show_menu, lambda pos: out({"island": pos}))
        self.sheet = panel("OpenView board", through=True)
        self.sheet_view = BoardView.alloc().initWithFrame_(AK.NSMakeRect(0, 0, 1, 1))
        self.sheet_view.board, self.sheet_view.island = self.board, self.isl
        self.sheet.setContentView_(self.sheet_view)
        threading.Thread(target=self.reader, daemon=True).start()
        t = AK.NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(0.04, self, "pump:", None, True)
        AK.NSRunLoop.currentRunLoop().addTimer_forMode_(t, AK.NSRunLoopCommonModes)           # also while the menu is open
        self.report(True)
        out({"ready": True, "layer": True})

    @objc.python_method
    def reader(self):
        for ln in sys.stdin:
            try:
                self.inbox.put(json.loads(ln))
            except json.JSONDecodeError:
                continue
        self.inbox.put({"quit": True})   # OpenView is gone

    @objc.python_method
    def redraw(self):
        if not (self.board["marks"] or self.board["aim"] or self.board["frame"]):
            return self.sheet.orderOut_(None)
        self.sheet.setFrame_display_(screen().frame(), False)
        self.sheet_view.setNeedsDisplay_(True)
        self.sheet.orderFrontRegardless()
        self.isl.win.orderFrontRegardless() if self.isl.visible else None

    @objc.python_method
    def let_go(self):
        """The ring of a question goes with the question."""
        if self.board["aim"] and self.board["aim"]["hold"]:
            self.board["aim"] = None
        self.redraw()

    @objc.python_method
    def answer(self, ok, why):
        c, self.confirm = self.confirm, None
        if c:
            self.isl.m.asked()
            self.isl.dirty = True
            self.let_go()
            out({"confirm": {"id": c["id"], "ok": ok, "why": why}})

    @objc.python_method
    def close_now(self):
        self.board.update(marks=[], aim=None, frame=False)
        self.redraw()
        self.isl.show(False)   # at once: ending the task and the microphone takes a moment
        out({"close": True})

    @objc.python_method
    def clicked(self, name):
        if name == "stop":
            out({"stop": True})
        elif name == "close":
            self.close_now()
        elif name == "gear":
            self.menu_at_gear()
        elif name in ("yes", "no"):
            self.answer(name == "yes", "button")
        else:
            self.pick(name)

    @objc.python_method
    def menu_at_gear(self):
        (x, y, _, _), b = self.isl.box(), self.isl.layout.get("gear") or [0, 0, 0, 0]
        # not from inside the click: the menu keeps the program busy until it is closed
        self.performSelector_withObject_afterDelay_("openMenu:", [x + b[0], y + b[1] + b[3] + 4], 0.01)

    def openMenu_(self, at):
        self.show_menu(*at)

    @objc.python_method
    def show_menu(self, x, y):
        if self.menu is not None:
            return
        m, dark = self.isl.m, self.isl.theme == "dark"
        items = (("type", "Type a Task…"), *((("mic", f"Turn the Microphone {'Off' if m.mic else 'On'}"),) if m.mic is not None else ()), ("changes", "What Changed…"),
                 *((("undo", "Undo Last Task"),) if m.can_undo and not m.busy else ()), None, ("settings", "Settings…"), ("phone", "Phone…"), ("log", "Open the Log"), None,
                 ("top", "Back to the Top Middle"), ("corner", "Next Corner"), None, ("light" if dark else "dark", "Light Look" if dark else "Dark Look"), None, ("quit", "Quit OpenView"))
        self.menu = AK.NSMenu.alloc().initWithTitle_("OpenView")
        self.menu.setAutoenablesItems_(False)
        for i in items:
            if i is None:
                self.menu.addItem_(AK.NSMenuItem.separatorItem())
                continue
            it = self.menu.addItemWithTitle_action_keyEquivalent_(i[1], "picked:", "")
            it.setTarget_(self)
            it.setRepresentedObject_(i[0])
        self.report(True)
        out({"menu_shown": True})
        try:
            self.menu.popUpMenuPositioningItem_atLocation_inView_(None, flip(x, y, 0, 0).origin, None)
        finally:
            self.menu = None
            self.report(True)

    def picked_(self, item):
        self.pick(str(item.representedObject()))

    @objc.python_method
    def pick(self, key):
        isl = self.isl
        out({"menu_pick": key})
        if key == "type":
            self.open_typer()
        elif key == "mic":
            isl.m.handle({"mic": not isl.m.mic})
            isl.dirty = True
            out({"mic": isl.m.mic})
        elif key == "undo":
            isl.m.can_undo, isl.dirty = False, True
            out({"undo": True})
        elif key == "changes":
            out({"changes": True})
        elif key in ("settings", "phone"):
            try:
                from .app import launch
                launch(key)
            except Exception:   # noqa: BLE001
                pass
        elif key == "log":
            from .app import LOG
            subprocess.Popen(["open", "-t", str(LOG)])
        elif key == "top":
            isl.pos = isl.away = None
            isl.dirty = True
            save_pos(None)
            out({"island": None})
        elif key == "corner":
            self.next_place()
        elif key in ("light", "dark"):
            try:
                from .app import load, save
                s = load()
                s["island_theme"] = key
                save(s)
            except Exception:   # noqa: BLE001
                pass
            isl.choice, isl.dirty = key, True
        elif key == "quit":
            self.close_now()

    @objc.python_method
    def next_place(self):
        ax, ay, aw, ah = work_area()
        W, H = self.isl.size
        right, left, low = ax + aw - W // 2, ax + W // 2, ay + ah - H
        ps, cur, i = [None, {"cx": right, "top": ay}, {"cx": right, "top": low}, {"cx": ax + aw // 2, "top": low}, {"cx": left, "top": low}, {"cx": left, "top": ay}], self.isl.pos, 0
        if cur is not None:
            near = [abs(p["cx"] - cur["cx"]) + abs(p["top"] - cur["top"]) if p else 1e9 for p in ps]
            i = near.index(min(near)) if min(near) < 40 else 0
        self.isl.pos, self.isl.away, self.isl.dirty = ps[(i + 1) % len(ps)], None, True
        save_pos(self.isl.pos)
        out({"island": self.isl.pos})

    # ---------- typing instead of talking ----------
    @objc.python_method
    def open_typer(self):
        """A small box under the island that has the keyboard until Return or Escape; the program in front stays in front."""
        if self.typer is not None or self.confirm:
            return
        (x, y, w, h), wide = self.isl.box(), 420
        win = panel("Type a task for OpenView")
        win.takes_keys = True
        win.setOpaque_(True)
        win.setHasShadow_(True)
        win.setBackgroundColor_(AK.NSColor.windowBackgroundColor())
        win.setFrame_display_(flip(x + (w - wide) // 2, y + h - 8 if y + h + 40 < screen().frame().size.height else y - 40, wide, 40), True)
        field = AK.NSTextField.alloc().initWithFrame_(AK.NSMakeRect(8, 8, wide - 16, 24))
        field.setFont_(AK.NSFont.systemFontOfSize_(14))
        field.setPlaceholderString_("What should I do?")
        field.setDelegate_(self)
        win.contentView().addSubview_(field)
        self.typer = win, field
        out({"typing": True})
        win.makeKeyAndOrderFront_(None)
        win.makeFirstResponder_(field)

    @objc.python_method
    def close_typer(self):
        if self.typer is not None:
            t, self.typer = self.typer, None
            t[0].orderOut_(None)
            out({"typing": False})

    def control_textView_doCommandBySelector_(self, control, view, what):
        if what in ("insertNewline:", b"insertNewline:"):
            text = str(control.stringValue()).strip()
            if text:
                out({"typed": text})
            self.close_typer()
            return True
        if what in ("cancelOperation:", b"cancelOperation:"):
            self.close_typer()
            return True
        return False

    # ---------- messages ----------
    @objc.python_method
    def report(self, force=False):
        rep = {**dict.fromkeys(BUTTONS), **self.isl.layout, "menu_open": self.menu is not None, "theme": self.isl.theme, "still": self.isl.wishes["still"]}
        if force or rep != self.told:
            self.told = rep
            out({"layout": rep})

    @objc.python_method
    def handle(self, d):
        isl, board = self.isl, self.board
        if "quit" in d:
            return AK.NSApp.terminate_(None)
        if "target" in d:
            board["marks"] = [{"shape": "box", "box": d["target"]}] if d["target"] else []
        if "marks" in d:
            board["marks"] = d["marks"] or []
        if "aim" in d:
            a = d["aim"]
            board["aim"] = {"box": a["box"], "label": a["label"].replace(" · ", " "), "t": time.time(), "hold": bool(a.get("hold"))} if a else None
        if d.get("show"):
            isl.show(True)
        if "confirm" in d:
            self.close_typer()                 # typed words never answer a question
            self.confirm = {"id": d["confirm"]["id"], "until": time.time() + d["confirm"].get("seconds", 15)}
        isl.m.handle(d)
        isl.dirty = True
        if self.confirm and isl.m.confirm is None:                         # the question was answered elsewhere
            self.confirm = None
            self.let_go()
        line = frame_level(isl.m.state, isl.m.busy) > 0 and not isl.m.confirm
        if line != board["frame"] or {"target", "marks", "aim"} & set(d):
            board["frame"] = line
            self.redraw()
        if "edge" in d:                   # the agent wants to click where the island is
            isl.away = "bottom" if d["edge"] == "bottom" else "top"
        if "busy" in d and not d["busy"]:             # not sooner: it could come back under a click of the agent
            isl.away = None
        if d.get("type") is not None:
            self.open_typer() if d["type"] else self.close_typer()
        if "theme" in d:
            isl.choice = d["theme"]
        for k, name in (("contrast", "more"), ("reduced-motion", "still")):    # tests: as if the system had said so
            if k in d:
                self.forced[name] = bool(d[k])
                isl.wishes = {**isl.wishes, **self.forced}
        if "hover" in d:                  # tests: the pointer on the island
            isl.pointer, isl.pointer_t = (isl.size[0] / 2, 1) if d["hover"] else None, 0.0
        if "key" in d:
            if d["key"] in ("yes", "no") and self.confirm:
                self.answer(d["key"] == "yes", "key")
            elif d["key"] == "move":
                self.next_place()
        if d.get("menu") == "open":
            self.menu_at_gear()
        elif d.get("menu") == "close" and self.menu is not None:
            self.menu.cancelTracking()
        if d.get("pick"):
            self.pick(d["pick"])

    def pump_(self, _timer):
        """Messages, the question's countdown, the clock, and a new frame when something moves or has changed."""
        try:
            while True:
                self.handle(self.inbox.get_nowait())
        except queue.Empty:
            pass
        isl, now = self.isl, time.time()
        self.tick += 1
        if self.confirm and now >= self.confirm["until"]:
            self.answer(False, "timeout")   # no answer means no
        a = self.board["aim"]
        if a and not a["hold"] and now - a["t"] > AIM_LIFE:
            self.board["aim"] = None
            self.redraw()
        if self.tick % 50 == 0:              # the settings window may change the look, and so may the system
            try:
                from .app import SETTINGS
                mt = SETTINGS.stat().st_mtime
                if self.mtime is not None and mt != self.mtime:
                    isl.choice, isl.dirty = theme_now(), True
                self.mtime = mt
            except (OSError, ImportError):
                pass
            w = {**wishes(), **self.forced}
            isl.dirty |= w != isl.wishes
            isl.wishes = w
        was = (isl.m.rest, isl.m.open, isl.m.words, isl.m.state)
        if now - isl.pointer_t > (0.15 if isl.pointer else 0.6) and self.menu is None:
            isl.m.point(isl.pointer is not None)
        isl.m.step(now)
        isl.dirty |= was != (isl.m.rest, isl.m.open, isl.m.words, isl.m.state) or isl.art.moving
        slow = (isl.m.timer or isl.m.confirm or isl.m.can_undo) and self.tick % 6 == 0       # the seconds
        if isl.visible and (isl.dirty or slow or isl.m.moves(isl.wishes["still"], now - isl.art.t0)):
            isl.render()
            self.report()


def main():
    app = AK.NSApplication.sharedApplication()
    app.setActivationPolicy_(AK.NSApplicationActivationPolicyAccessory)       # no icon in the Dock, no menu bar of its own
    a = App.alloc().init()
    a.begin()
    app.run()


if __name__ == "__main__":
    main()
