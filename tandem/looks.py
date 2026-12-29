"""How the words of a document look: colors, sizes, bold, alignment, backgrounds. Read from the file, because the window and its
accessibility tree tell little of it, and a model without pictures could only guess ("make it the same color as the title")."""
from __future__ import annotations

import colorsys
import posixpath
import re

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
PP = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
ALIGN = {"ctr": "centered", "r": "right-aligned", "just": "justified", "center": "centered", "right": "right-aligned", "end": "right-aligned", "both": "justified"}
BODY = {None: "body", "obj": "body", "subTitle": "body", "ctrTitle": "title"}


def joined(runs: list[tuple[str, str]]) -> str:
    """[(text, look)] -> what to say behind the paragraph; one note if all of it looks the same."""
    out: list[list[str]] = []
    for text, look in runs:
        if out and (out[-1][1] == look or not text.strip()):
            out[-1][0] += text
        elif text.strip():
            out.append([text, look])
    if len(out) < 2:
        return out[0][1] if out else ""
    said = [f"{' '.join(t.split())[:30]!r} {k or 'plain'}" for t, k in out[:6]]
    return "; ".join(said) + (f"; {len(out) - 6} more pieces" if len(out) > 6 else "")


class Slides:
    """The looks of a .pptx. A slide takes over from its layout what it does not say itself, and that from its master."""

    def __init__(self, z, xml):
        self.z, self.xml, self.parts, self.masters = z, xml, {}, {}
        self.defaults = self._part("ppt/presentation.xml").find(PP + "defaultTextStyle")

    def _part(self, name: str):
        if name not in self.parts:
            self.parts[name] = self.xml(self.z, name)
        return self.parts[name]

    def _next(self, name: str, kind: str) -> str | None:
        d, f = posixpath.split(name)
        try:
            for r in self._part(f"{d}/_rels/{f}.rels"):
                if r.get("Type", "").endswith("/" + kind):
                    t = r.get("Target")
                    return t.lstrip("/") if t.startswith("/") else posixpath.normpath(posixpath.join(d, t))
        except KeyError:
            pass
        return None

    def open(self, name: str):
        """Make this slide the one that is asked about."""
        layout = self._next(name, "slideLayout")
        master = self._next(layout, "slideMaster") if layout else None
        theme = self._next(master, "theme") if master else None
        self.levels = [self._part(n) for n in (name, layout, master) if n]
        self.master = self._part(master) if master else None
        self.colors, self.map = {}, {}
        if theme:
            scheme = self._part(theme).find(f".//{A}clrScheme")
            for c in scheme if scheme is not None else ():
                if len(c):
                    self.colors[c.tag.removeprefix(A)] = (c[0].get("lastClr") or c[0].get("val") or "").lower()
        m = self.master.find(PP + "clrMap") if self.master is not None else None
        self.map = dict(m.attrib) if m is not None else {}

    def color(self, fill) -> str:
        """#rrggbb of a fill, '' if it has none that can be told."""
        c = next(iter(fill), None) if fill is not None else None
        if c is None:
            return ""
        kind, val = c.tag.removeprefix(A), c.get("val") or ""
        rgb = val.lower() if kind == "srgbClr" else (c.get("lastClr") or "").lower() if kind == "sysClr" else self.colors.get(self.map.get(val, val), "") if kind == "schemeClr" else ""
        if not re.fullmatch("[0-9a-f]{6}", rgb):
            return ""
        h, light, s = colorsys.rgb_to_hls(*(int(rgb[i:i + 2], 16) / 255 for i in (0, 2, 4)))
        for x in c:
            n, v = x.tag.removeprefix(A), int(x.get("val") or 0) / 100000 if (x.get("val") or "").lstrip("-").isdigit() else 1
            light = light * v if n in ("lumMod", "shade") else light + v if n == "lumOff" else 1 - (1 - light) * v if n == "tint" else light
        return "#" + "".join(f"{round(v * 255):02x}" for v in colorsys.hls_to_rgb(h, min(1, max(0, light)), s))

    def _places(self, sp):
        """The shape itself, then the places in the layout and the master that it fills."""
        ph = sp.find(f"{PP}nvSpPr/{PP}nvPr/{PP}ph")
        yield sp
        if ph is None:
            return
        kind, idx = ph.get("type"), ph.get("idx")
        for level in self.levels[1:]:
            found = [(q, x) for x in level.iter(PP + "sp") if (q := x.find(f"{PP}nvSpPr/{PP}nvPr/{PP}ph")) is not None]
            hit = next((x for q, x in found if idx is not None and q.get("idx") == idx and level is not self.master), None) or \
                next((x for q, x in found if BODY.get(q.get("type"), q.get("type")) == BODY.get(kind, kind)), None)
            if hit is not None:
                yield hit

    def _styles(self, sp, level: int):
        """Where a paragraph of this level gets its looks from, nearest first."""
        tag = f"{A}lvl{level + 1}pPr"
        for x in self._places(sp):
            if (s := x.find(f"{PP}txBody/{A}lstStyle/{tag}")) is not None:
                yield s
        ph = sp.find(f"{PP}nvSpPr/{PP}nvPr/{PP}ph")
        kind = None if ph is None else BODY.get(ph.get("type"), ph.get("type"))
        styles = self.master.find(PP + "txStyles") if self.master is not None else None
        group = styles.find(PP + {"title": "titleStyle", "body": "bodyStyle"}.get(kind, "otherStyle")) if styles is not None else None
        for g in (group, self.defaults):
            if g is not None and (s := g.find(tag)) is not None:
                yield s

    def text(self, sp) -> str:
        runs, sides = [], []
        for p in sp.findall(f"{PP}txBody/{A}p"):
            own = p.find(A + "pPr")
            styles = list(self._styles(sp, int(own.get("lvl", 0)) if own is not None else 0))
            for r in p.findall(A + "r"):
                t = "".join(x.text or "" for x in r.iter(A + "t"))
                rp = r.find(A + "rPr")
                chain = [x for x in (rp, *(s.find(A + "defRPr") for s in styles)) if x is not None]
                get = lambda k: next((x.get(k) for x in chain if x.get(k) is not None), None)  # noqa: E731
                color = next((c for x in chain if (c := self.color(x.find(A + "solidFill")))), "")
                font = rp.find(A + "latin") if rp is not None else None
                size = get("sz")
                runs.append((t, ", ".join(x for x in (
                    f"{int(size) / 100:g} pt" if size and size.isdigit() else "", color, "bold" if get("b") in ("1", "true") else "", "italic" if get("i") in ("1", "true") else "",
                    "underlined" if get("u") not in (None, "none") else "", "struck through" if get("strike") not in (None, "noStrike") else "",
                    "" if font is None or (font.get("typeface") or "+").startswith("+") else font.get("typeface")) if x)))
            if any(x.text and x.text.strip() for x in p.iter(A + "t")):
                sides.append(next((ALIGN.get(x.get("algn"), "") for x in (own, *styles) if x is not None and x.get("algn")), ""))
        side = sides[0] if sides and len(set(sides)) == 1 else "differently aligned" if sides else ""
        return ", ".join(x for x in (joined(runs), side) if x)

    def place(self, sp) -> str:
        for x in self._places(sp) if sp.tag == PP + "sp" else (sp,):
            f = x.find(f"{PP}spPr/{A}xfrm")
            f = x.find(PP + "xfrm") if f is None else f
            if f is not None and f.find(A + "off") is not None and f.find(A + "ext") is not None:
                o, e = f.find(A + "off"), f.find(A + "ext")
                x, y, w, h = (int(n) / 360000 for n in (o.get("x"), o.get("y"), e.get("cx"), e.get("cy")))
                return f"{w:.1f} x {h:.1f} cm at {x:.1f}, {y:.1f}"
        return ""

    def shape(self, sp, top: bool) -> str:
        """Everything about one shape, for behind its words."""
        fill = self.color(sp.find(f"{PP}spPr/{A}solidFill"))
        return "; ".join(x for x in (self.text(sp) if sp.tag == PP + "sp" else "", f"filled {fill}" if fill else "", self.place(sp) if top else "") if x)

    def background(self) -> str:
        for level in self.levels:
            bg = level.find(f"{PP}cSld/{PP}bg")
            if bg is None:
                continue
            pr, ref = bg.find(PP + "bgPr"), bg.find(PP + "bgRef")
            if pr is not None:
                c = self.color(pr.find(A + "solidFill"))
                return c or ("a picture" if pr.find(A + "blipFill") is not None else "a color gradient" if pr.find(A + "gradFill") is not None else "")
            return self.color(ref) if ref is not None else ""
        return ""


CM = {"cm": 1, "mm": 0.1, "in": 2.54, "pt": 2.54 / 72}


def tab_stops(stops) -> str:
    """[("right", 16.0), ...] -> 'tab stop: right at 16 cm'. "" = none, also where the style has some."""
    kinds = {None: "left", "start": "left", "end": "right"}
    said = [f"{kinds.get(k, k)} at {round(at, 1):g} cm" for k, at in stops]
    return f"tab stop{'s' if len(said) > 1 else ''}: {', '.join(said[:6])}" if said else ""


class Pages:
    """The looks of a .docx: only what differs from the usual text of the document."""

    def __init__(self, z, xml):
        self.styles, self.base = {}, {}
        try:
            root = xml(z, "word/styles.xml")
        except KeyError:
            return
        for s in root.findall(W + "style"):
            self.styles[s.get(W + "styleId")] = s
        self.base = self._run(root.find(f"{W}docDefaults/{W}rPrDefault/{W}rPr"))
        normal = next((s for s in self.styles.values() if s.get(W + "default") in ("1", "true") and s.get(W + "type") == "paragraph"), None)
        self.normal = normal.get(W + "styleId") if normal is not None else None
        self.base.update(self._style(self.normal)[0])
        self.side = {**self._par(root.find(f"{W}docDefaults/{W}pPrDefault/{W}pPr")), **self._style(self.normal)[1]}

    normal, side = None, {}

    @staticmethod
    def _run(rp) -> dict:
        out = {}
        if rp is None:
            return out
        val = lambda k: (x.get(W + "val") if (x := rp.find(W + k)) is not None else None)  # noqa: E731
        for k, name in (("b", "bold"), ("i", "italic"), ("strike", "struck through"), ("caps", "all capitals"), ("smallCaps", "small capitals")):
            if rp.find(W + k) is not None:
                out[name] = name if val(k) not in ("0", "false", "off") else ""
        if rp.find(W + "u") is not None:
            out["u"] = "" if val("u") == "none" else "underlined"
        if (val("sz") or "").isdigit():
            out["size"] = f"{int(val('sz')) / 2:g} pt"
        if c := val("color"):
            out["color"] = f"#{c.lower()}" if re.fullmatch("[0-9A-Fa-f]{6}", c) else ""
        if c := val("highlight"):
            out["mark"] = "" if c == "none" else f"highlighted {c}"
        if c := val("vertAlign"):
            out["height"] = {"superscript": "superscript", "subscript": "subscript"}.get(c, "")
        if (f := rp.find(W + "rFonts")) is not None and f.get(W + "ascii"):
            out["font"] = f.get(W + "ascii")
        return out

    @staticmethod
    def _par(pp) -> dict:
        out = {}
        if pp is None:
            return out
        if (x := pp.find(W + "jc")) is not None:
            out["side"] = ALIGN.get(x.get(W + "val"), "left-aligned")
        if (x := pp.find(W + "spacing")) is not None and re.fullmatch(r"\d+(\.\d+)?", x.get(W + "line") or "") and x.get(W + "lineRule", "auto") == "auto":
            out["lines"] = f"line spacing {round(float(x.get(W + 'line')) / 240, 2):g}"
        if (x := pp.find(W + "tabs")) is not None:
            out["tabs"] = tab_stops((t.get(W + "val"), float(t.get(W + "pos")) / 567) for t in x.findall(W + "tab")
                                    if t.get(W + "val") not in ("clear", "num", "bar") and re.fullmatch(r"-?\d+", t.get(W + "pos") or ""))
        return out

    def _style(self, name, deep: int = 0) -> tuple[dict, dict]:
        s = self.styles.get(name)
        if s is None or deep > 12:
            return {}, {}
        up = s.find(W + "basedOn")
        run, par = self._style(up.get(W + "val"), deep + 1) if up is not None else ({}, {})
        return {**run, **self._run(s.find(W + "rPr"))}, {**par, **self._par(s.find(W + "pPr"))}

    def usual(self) -> str:
        return ", ".join(x for x in (self.base.get("font"), self.base.get("size"), self.side.get("lines"), self.side.get("side")) if x)

    def text(self, p) -> str:
        pp = p.find(W + "pPr")
        style = pp.find(W + "pStyle") if pp is not None else None
        run, par = self._style(style.get(W + "val") if style is not None else self.normal)
        runs = []
        for r in p.iter(W + "r"):
            t = "".join(x.text or "" for x in r.iter(W + "t"))
            rp = r.find(W + "rPr")
            ch = rp.find(W + "rStyle") if rp is not None else None
            now = {**self.base, **run, **(self._style(ch.get(W + "val"))[0] if ch is not None else {}), **self._run(rp)}
            runs.append((t, ", ".join(v for k, v in now.items() if v and v != self.base.get(k))))
        par = {**self.side, **par, **self._par(pp)}
        extra = [v for k, v in par.items() if v and v != self.side.get(k, "left-aligned" if k == "side" else "line spacing 1")]
        return ", ".join(x for x in (joined(runs), *extra) if x)


ST = "{urn:oasis:names:tc:opendocument:xmlns:style:1.0}"
FO = "{urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0}"
OO = "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}"
TX = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
DR = "{urn:oasis:names:tc:opendocument:xmlns:drawing:1.0}"
PR = "{urn:oasis:names:tc:opendocument:xmlns:presentation:1.0}"
SV = "{urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0}"


class Open:
    """The looks of LibreOffice's own files (.odt, .odp). Every paragraph, piece of text and shape names its style, and a style names
    the one it builds on."""

    def __init__(self, z, xml, content):
        self.styles, self.defaults, self.masters, self.pages = {}, {}, {}, {}
        try:
            common = xml(z, "styles.xml")
        except KeyError:
            common = None
        # a file calls its fonts Calibri1, Calibri2 and tells in one place what they are
        self.fonts = {f.get(ST + "name"): f.get(SV + "font-family") or f.get(ST + "name") for root in (common, content) if root is not None for f in root.iter(ST + "font-face")}
        for root, part in ((common, "styles"), (content, "automatic-styles")):      # the same name in both: the one in the content counts
            for s in root.iterfind(f"{OO}{part}/*") if root is not None else ():
                if s.tag == ST + "style":
                    self.styles[s.get(ST + "family"), s.get(ST + "name")] = s
                elif s.tag == ST + "default-style":
                    self.defaults[s.get(ST + "family")] = s
        if common is not None:
            self.pages = {s.get(ST + "name"): s for s in common.iterfind(OO + "automatic-styles/*") if s.get(ST + "family") == "drawing-page"}
            self.masters = {m.get(ST + "name"): m for m in common.iter(ST + "master-page")}
        self.base, self.side = self._style("paragraph", "Standard")

    def _run(self, tp) -> dict:
        out = {}
        if tp is None:
            return out
        for k, name, usual in ((FO + "font-weight", "bold", ("normal", "400")), (FO + "font-style", "italic", ("normal",)), (ST + "text-underline-style", "underlined", ("none",)),
                               (ST + "text-line-through-style", "struck through", ("none",)), (FO + "text-transform", "all capitals", ("none", "lowercase", "capitalize"))):
            if tp.get(k):
                out[name] = "" if tp.get(k) in usual else name
        if (v := tp.get(FO + "font-size") or "").endswith("pt"):
            out["size"] = f"{float(v[:-2]):g} pt"
        if re.fullmatch("#[0-9A-Fa-f]{6}", v := tp.get(FO + "color") or ""):
            out["color"] = v.lower()
        if tp.get(ST + "use-window-font-color") == "true":
            out["color"] = ""
        if v := tp.get(FO + "background-color"):
            out["mark"] = "" if v == "transparent" else f"highlighted {v.lower()}"
        if v := tp.get(ST + "text-position"):
            out["height"] = "superscript" if v.startswith("super") else "subscript" if v.startswith("sub") else ""
        if v := tp.get(ST + "font-name") or tp.get(FO + "font-family"):
            out["font"] = self.fonts.get(v, v).strip("'")
        return out

    @staticmethod
    def _par(pp) -> dict:
        out = {}
        if pp is None:
            return out
        if v := pp.get(FO + "text-align"):
            out["side"] = {"justify": "justified"}.get(v) or ALIGN.get(v, "left-aligned")
        if (v := pp.get(FO + "line-height") or "").endswith("%"):
            out["lines"] = f"line spacing {float(v[:-1]) / 100:.4g}"
        if (x := pp.find(ST + "tab-stops")) is not None:
            out["tabs"] = tab_stops((t.get(ST + "type") if t.get(ST + "type") != "char" else "decimal", float(m[1]) * CM[m[2]]) for t in x.findall(ST + "tab-stop")
                                    if (m := re.fullmatch(r"(-?[\d.]+)(cm|mm|in|pt)", t.get(ST + "position") or "")))
        return out

    def _chain(self, family: str, name: str | None) -> list:
        """The style and what it builds on, the farthest first."""
        out = []
        while (s := self.styles.get((family, name))) is not None and len(out) < 12:
            out.append(s)
            name = s.get(ST + "parent-style-name")
        return out[::-1]

    def _style(self, family: str, name: str | None) -> tuple[dict, dict]:
        run, par = {}, {}
        for s in ([self.defaults[family]] if family in self.defaults else []) + self._chain(family, name):
            run.update(self._run(s.find(ST + "text-properties")))
            par.update(self._par(s.find(ST + "paragraph-properties")))
        return run, par

    def usual(self) -> str:
        return ", ".join(x for x in (self.base.get("font"), self.base.get("size"), self.side.get("lines"), self.side.get("side")) if x)

    def _pieces(self, el, run: dict) -> list[tuple[str, dict]]:
        out = [(el.text or "", run)]
        for c in el:
            if c.tag in (TX + "span", TX + "a"):
                own = {}
                for s in self._chain("text", c.get(TX + "style-name")):
                    own.update(self._run(s.find(ST + "text-properties")))
                out += self._pieces(c, {**run, **own})
            elif c.tag == TX + "s":
                out.append((" ", run))
            out.append((c.tail or "", run))
        return out

    def text(self, p) -> str:
        """One paragraph of a text: only what differs from the usual text."""
        run, par = self._style("paragraph", p.get(TX + "style-name"))
        runs = [(t, ", ".join(v for k, v in now.items() if v and v != self.base.get(k))) for t, now in self._pieces(p, run) if t]
        extra = [v for k, v in par.items() if v and v != self.side.get(k, "left-aligned" if k == "side" else "line spacing 1")]
        return ", ".join(x for x in (joined(runs), *extra) if x)

    def shape(self, el, size=lambda v: 0.0) -> str:
        """Everything about one shape of a slide, for behind its words."""
        family, name = ("presentation", el.get(PR + "style-name")) if el.get(PR + "style-name") else ("graphic", el.get(DR + "style-name"))
        base, side = self._style("graphic", None)
        fill = {}
        for s in self._chain(family, name):
            base.update(self._run(s.find(ST + "text-properties")))
            side.update(self._par(s.find(ST + "paragraph-properties")))
            g = s.find(ST + "graphic-properties")
            fill.update({k: g.get(DR + k) for k in ("fill", "fill-color") if g is not None and g.get(DR + k)})
        runs, sides = [], []
        for p in el.iter(TX + "p"):
            run, par = dict(base), dict(side)
            for s in self._chain("paragraph", p.get(TX + "style-name")):
                run.update(self._run(s.find(ST + "text-properties")))
                par.update(self._par(s.find(ST + "paragraph-properties")))
            pieces = [(t, ", ".join(now[k] for k in ("size", "color", "bold", "italic", "underlined", "struck through", "font") if now.get(k))) for t, now in self._pieces(p, run) if t]
            runs += pieces
            if any(t.strip() for t, _ in pieces):
                sides.append("" if par.get("side") == "left-aligned" else par.get("side") or "")
        at = ""
        if all(el.get(SV + k) for k in ("width", "height", "x", "y")):
            w, h, x, y = (size(el.get(SV + k)) for k in ("width", "height", "x", "y"))
            at = f"{w:.1f} x {h:.1f} cm at {x:.1f}, {y:.1f}"
        words = ", ".join(x for x in (joined(runs), sides[0] if sides and len(set(sides)) == 1 else "differently aligned" if sides else "") if x)
        return "; ".join(x for x in (words, f"filled {fill['fill-color'].lower()}" if fill.get("fill") == "solid" and fill.get("fill-color") else "", at) if x)

    def background(self, page) -> str:
        master = self.masters.get(page.get(DR + "master-page-name"))
        for s in (self.styles.get(("drawing-page", page.get(DR + "style-name"))), self.pages.get(master.get(DR + "style-name")) if master is not None else None):
            g = s.find(ST + "drawing-page-properties") if s is not None else None
            kind = g.get(DR + "fill") if g is not None else None
            if kind == "solid" and g.get(DR + "fill-color"):
                return g.get(DR + "fill-color").lower()
            if kind in ("bitmap", "gradient"):
                return "a picture" if kind == "bitmap" else "a color gradient"
            if kind == "none" and s is not None and master is None:
                return ""
        return ""
