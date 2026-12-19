"""M0: can the local model find UI targets? Raw pixel pointing vs picking an a11y id."""
import base64, json, re, sys, time, urllib.request
sys.path.insert(0, ".")
from tandem.a11y import snapshot

OLLAMA = "http://127.0.0.1:11436"
MODEL = sys.argv[2] if len(sys.argv) > 2 else "qwen3.5:4b"
TARGETS = [  # description, accepted element names (or role:text)
 ("the File menu", ["File"]), ("the menu that has find and replace", ["Search@menu"]),
 ("the spreadsheet file", ["budget.csv"]), ("the photo", ["holiday.jpg"]),
 ("the April invoice", ["invoice-april.pdf"]), ("the March invoice", ["invoice-march.pdf"]),
 ("the plain text notes file", ["notes.txt"]), ("the Documents folder in the sidebar", ["Documents"]),
 ("the trash", ["Trash"]), ("the magnifying glass search button", ["Search@check box"]),
 ("the hamburger menu button", ["Open Menu"]), ("the back arrow", ["Back"]),
 ("the split view button", ["Split"]), ("the text editing area of the editor", ["@text"]),
 ("the Help menu", ["Help"]), ("the location bar showing the current folder", ["Edit mode", "Downloads@button", "Go to Location on Path"]),
 ("the home folder in the sidebar", ["Home"]), ("the button that changes how files are displayed", ["View Settings"]),
 ("the Edit menu", ["Edit@menu"]), ("recent files", ["Recent Files"]),
]

def ok_el(e, accepted):
    for a in accepted:
        name, _, role = a.partition("@")
        if (not name or e.name == name) and (not role or e.role == role):
            return True
    return False

def chat(prompt, img_b64):
    body = {"model": MODEL, "stream": False, "think": False, "options": {"temperature": 0, "num_ctx": 8192},
            "messages": [{"role": "user", "content": prompt, "images": [img_b64]}]}
    req = urllib.request.Request(OLLAMA + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    t = time.time(); r = json.load(urllib.request.urlopen(req, timeout=300)); return r["message"]["content"], time.time() - t

def main():
    img = base64.b64encode(open(sys.argv[1], "rb").read()).decode()
    els = snapshot()
    listing = "\n".join(e.line() for e in els)
    res = {"point_abs": 0, "point_k": 0, "pick": 0, "n": len(TARGETS), "t_point": [], "t_pick": []}
    for desc, acc in TARGETS:
        goods = [e for e in els if ok_el(e, acc)]
        assert goods, desc
        out, dt = chat(f"This is a 1280x800 screenshot. Point at {desc}. Reply only JSON {{\"x\": int, \"y\": int}}.", img)
        res["t_point"].append(dt)
        m = re.findall(r"-?\d+(?:\.\d+)?", out.replace("point_2d", "").replace("bbox_2d", ""))
        hit_abs = hit_k = False
        if len(m) >= 2:
            x, y = float(m[0]), float(m[1])
            inside = lambda px, py: any(g.box[0] <= px <= g.box[0] + g.box[2] and g.box[1] <= py <= g.box[1] + g.box[3] for g in goods)
            hit_abs = inside(x, y); hit_k = inside(x * 1280 / 1000, y * 800 / 1000)
        res["point_abs"] += hit_abs; res["point_k"] += hit_k
        out2, dt2 = chat("Screenshot plus the list of on-screen elements:\n" + listing +
                         f"\n\nWhich element is {desc}? Reply only JSON {{\"id\": int}}.", img)
        res["t_pick"].append(dt2)
        m2 = re.search(r"\d+", out2); pid = int(m2.group()) if m2 else -1
        hit_pick = any(g.id == pid for g in goods); res["pick"] += hit_pick
        print(f"{desc[:45]:45s} point={out.strip()[:28]:28s} abs={int(hit_abs)} k={int(hit_k)} | pick={pid} {int(hit_pick)} ({dt:.1f}s/{dt2:.1f}s)", flush=True)
    for k in ("t_point", "t_pick"):
        v = sorted(res[k]); res[k] = {"median": round(v[len(v)//2], 2), "max": round(v[-1], 2)}
    print(json.dumps(res))

main()
