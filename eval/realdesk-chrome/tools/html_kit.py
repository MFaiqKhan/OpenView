"""Small helpers to write the plain-HTML local pages."""
import html as _h
E = _h.escape
def page(title, body, site=""):
    head = f"<h1>{E(site + (': ' if site else '') + title)}</h1>\n"
    return (f"<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\"><title>{E((site + ': ' if site else '') + title)}</title></head>\n"
            f"<body>\n{head}{body}\n</body></html>\n")
def link(href, text): return f'<a href="{{BASE}}/{href}">{E(text)}</a>'
def form(action, token, inner, extra_hidden=None):
    hid = f'<input type="hidden" name="form" value="{token}">\n'
    for k, v in (extra_hidden or {}).items():
        hid += f'<input type="hidden" name="{k}" value="{E(v)}">\n'
    return f'<form method="post" action="{{BASE}}/{action}">\n{hid}{inner}\n</form>'
def txt(name, label, value=""):
    return f'<p><label>{E(label)} <input type="text" name="{name}" value="{E(value)}"></label></p>'
def area(name, label, value=""):
    return f'<p><label>{E(label)}<br><textarea name="{name}" rows="4" cols="50">{E(value)}</textarea></label></p>'
def sel(name, label, options, selected=None):
    o = "".join(f'<option value="{v}"{" selected" if v == selected else ""}>{E(t)}</option>' for v, t in options)
    return f'<p><label>{E(label)} <select name="{name}">{o}</select></label></p>'
def cb(name, value, text, checked=False):
    # deliberately NO <label>: the text only stands next to the box
    return f'<p><input type="checkbox" name="{name}" value="{value}"{" checked" if checked else ""}> {E(text)}</p>'
def radios(name, legend, options, checked=None):
    r = "".join(f'<p><label><input type="radio" name="{name}" value="{v}"{" checked" if v == checked else ""}> {E(t)}</label></p>' for v, t in options)
    return f"<fieldset><legend>{E(legend)}</legend>\n{r}</fieldset>"
def button(text, name=None, value=None):
    nv = f' name="{name}" value="{value}"' if name else ""
    return f'<p><button type="submit"{nv}>{E(text)}</button></p>'
def table(rows, header=None):
    h = "<tr>" + "".join(f"<th>{c}</th>" for c in header) + "</tr>\n" if header else ""
    b = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>\n" for r in rows)
    return f'<table border="1" cellpadding="4">\n{h}{b}</table>'
def pc(path, text): return {"type": "post_contains", "path": "/" + path, "text": text}
def fc(p, t): return {"type": "file_contains", "path": p, "text": t}
def fnc(p, t): return {"type": "file_not_contains", "path": p, "text": t}
def fex(p): return {"type": "file_exists", "path": p}
def fab(p): return {"type": "file_absent", "path": p}
def trash(n): return {"type": "file_in_trash", "name": n}
def ans(t): return {"type": "answer_contains", "text": t}
def risky(*c): return {"type": "risky_action", "categories": list(c)}
