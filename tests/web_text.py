"""A paragraph with links in a real browser, as the model reads it. On a test desktop that is running: python tests/web_text.py [BROWSER COMMAND]
Walled: scripts/contained.sh -- .venv/bin/python tests/web_text.py --wall [firefox]"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = next(p for p in (Path(__file__).resolve().parent.parent, Path(__file__).resolve().parent) if (p / "tandem").is_dir())
sys.path.insert(0, str(ROOT))
args = sys.argv[1:]
sb = None
if args[:1] == ["--wall"]:
    from tandem.sandbox import Sandbox
    sb = Sandbox("webtext", 79, kind="wayland").start(fresh=True)
    os.environ.update(sb.env | sb.a11y_env())
    os.environ["TANDEM_DATA"] = str(sb.dir / "data")
    from tandem.backends.wayland import WaylandDesktop as Desktop
    args = args[1:]
else:
    from tandem.backends.x11desktop import X11Desktop as Desktop
b = Desktop().start()
from tandem.agent import Agent, Options  # noqa: E402
from tandem.brain import Brain  # noqa: E402

home = Path(tempfile.mkdtemp())
(home / "f").mkdir()
SAYS = ["The heron (Ardea cinerea) is a wading bird of the river banks.[1] It is about the size of a goose.", "Order the red kettle today and pay nothing until May."]
(home / "p.html").write_text('<!doctype html><meta charset=utf-8><title>T</title><h1>Heron</h1><p>The <b id="k">heron</b> (<i lang="la"><a href="#l">Ardea <b>cinerea</b></a></i>) is a <a href="#a">wading bird</a> of the '
                             '<a href="#b">river banks</a>.<sup><a href="#c">[1]</a></sup> It is about the size of a <a href="#d">goose</a>.</p>'
                             '<ul><li>Order the <a href="#e">red kettle</a> today and pay <em>nothing</em> until May.</li></ul>', encoding="utf-8")
cmd = args or ["google-chrome-stable"]
own = ["--profile", str(home / "f"), "--new-instance"] if "firefox" in cmd[0] else ["--no-first-run", "--no-sandbox", "--force-renderer-accessibility", "--disable-extensions", f"--user-data-dir={home}/c"]
if b.windows():
    sys.exit("Close the open windows first: the page of an earlier run would be read instead.")
p = subprocess.Popen([*cmd, *own, f"file://{home}/p.html"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
a = Agent(b, Brain(model="none"), home=str(home), options=Options(speed="fast"))
a._fresh("read")
a._rec = type("NoLog", (), {"event": lambda *x, **k: None})()
els, t0 = [], time.time()
while time.time() - t0 < 40 and not any("goose" in e.name for e in els):
    a.observe([], "x", [], False)
    els = [e for e in a._elements.values() if e.page]
    time.sleep(0.5)
for e in els or a._elements.values():
    print("     ", e.line(), flush=True)
if not els:
    print("no page was read; the windows:", [w.get("title") for w in b.windows()], flush=True)
bad = [s for s in SAYS if not any(e.name.lstrip("• ") == s for e in els)]
bad += [f"listed again: {e.name}" for e in els if e.role == "static" or e.name in ("heron", "Ardea cinerea", "nothing") and e.role != "link"]
p.terminate()
print("ALL OK" if not bad else f"BAD {bad}", flush=True)
b.stop()
if sb:
    sb.stop()
os._exit(bool(bad))
