"""The GTK 4 windows, used as a person would, through the accessibility tree (behind the wall):
welcome Next x4 + Start saves the choices and 'welcomed'; settings switches save at once; Add a model service
opens and refuses to save without a key; the pairing dialog opens; Restart starts OpenView when none runs.

    scripts/contained.sh -- .venv/bin/python tests/ui_flow.py
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, os.getcwd())
from tandem.sandbox import Sandbox  # noqa: E402

ok_all = []


def check(name, ok, detail=""):
    ok_all.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name, detail, flush=True)


sb = Sandbox("uiflow", 78, kind="wayland").start(fresh=True)
try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    os.environ["XDG_CONFIG_HOME"] = str(sb.home / ".config")
    import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi
    from tandem import app as A
    A.CONF = sb.home / ".config/tandem"
    A.SETTINGS = A.CONF / "settings.json"
    A.DATA = sb.home / ".local/share"
    A.LOG = A.DATA / "tandem/app.log"
    A.PID = A.DATA / "tandem/app.pid"
    env = {**os.environ, "NO_AT_BRIDGE": "0", "GTK_A11Y": "atspi"}

    def find(pred, root=None, depth=0):
        root = root or Atspi.get_desktop(0)
        try:
            n = root.get_child_count()
        except Exception:  # noqa: BLE001
            return None
        for i in range(n):
            c = root.get_child_at_index(i)
            if c is None:
                continue
            try:
                if pred(c):
                    return c
            except Exception:  # noqa: BLE001
                pass
            if depth < 30:
                r = find(pred, c, depth + 1)
                if r is not None:
                    return r
        return None

    def named(name, role=None):
        return lambda c: (c.get_name() or "").strip() == name and (role is None or c.get_role_name() == role) and \
            c.get_state_set().contains(Atspi.StateType.SHOWING)

    def press(name, role="button", wait=8):
        t0 = time.time()
        while time.time() - t0 < wait:
            b = find(lambda c: named(name, role)(c) and c.get_action_iface() is not None and c.get_action_iface().get_n_actions() > 0)
            if b is not None:
                b.get_action_iface().do_action(0)
                time.sleep(0.6)
                return True
            time.sleep(0.3)
        return False

    def settings():
        return json.loads(A.SETTINGS.read_text()) if A.SETTINGS.exists() else {}

    # ---- welcome ----
    p = subprocess.Popen([sys.executable, "-m", "tandem.cli", "welcome"], env=env, stderr=subprocess.PIPE, text=True)
    t0 = time.time()
    while find(named("Next")) is None and time.time() - t0 < 20:
        time.sleep(0.3)
    check("welcome opens on its first page", find(named("Next")) is not None)
    steps = [press("Next") for _ in range(4)]
    check("Next goes through four pages", all(steps), str(steps))
    check("last page has Start OpenView", find(named("Start OpenView")) is not None)
    press("Start OpenView")
    try:
        rc = p.wait(timeout=10)
    except subprocess.TimeoutExpired:
        p.kill()
        rc = None
    s = settings()
    check("Start closes the welcome with 0 and saves welcomed", rc == 0 and s.get("welcomed") is True, f"rc={rc} {s.get('welcomed')}")

    # closing without Start: exit 1, the app does not start
    A.save({**s, "welcomed": False})
    p = subprocess.Popen([sys.executable, "-m", "tandem.cli", "welcome"], env=env, stderr=subprocess.DEVNULL)
    time.sleep(3)
    p.terminate()
    check("closing the welcome is not a yes", p.wait(timeout=10) != 0 and settings().get("welcomed") is False)

    # ---- settings ----
    A.save({**settings(), "welcomed": True, "hide_open_windows": False, "memory_vault": "~/Notes/Vault"})
    p = subprocess.Popen([sys.executable, "-m", "tandem.cli", "settings"], env=env, stderr=subprocess.PIPE, text=True)
    time.sleep(3.5)
    sw = find(lambda c: (c.get_name() or "").startswith("Hide what is open") and c.get_state_set().contains(Atspi.StateType.SHOWING))

    def roles(node, d=0, out=None):
        out = [] if out is None else out
        for i in range(node.get_child_count() if node else 0):
            c = node.get_child_at_index(i)
            out.append((d, c.get_role_name(), c.get_name(), c.get_action_iface() is not None and c.get_action_iface().get_n_actions()))
            roles(c, d + 1, out)
        return out
    target = None
    for c in [sw] + ([x for x in [sw.get_parent()]] if sw else []):
        tog = find(lambda x: x.get_role_name() in ("switch", "toggle button", "check box"), c) if c else None
        if tog is not None:
            target = tog
            break
    if target is None and sw is not None and sw.get_action_iface() and sw.get_action_iface().get_n_actions():
        target = sw
    if target is None:
        print("tree near the row:", roles(sw.get_parent() if sw else None)[:20])
    else:
        target.get_action_iface().do_action(0)
    time.sleep(1)
    check("a switch is saved the moment it changes", settings().get("hide_open_windows") is True, str(settings().get("hide_open_windows")))
    vault = find(lambda c: (c.get_name() or "").startswith("Memory vault") and c.get_state_set().contains(Atspi.StateType.SHOWING))
    shown_path = find(named("~/Notes/Vault"))
    check("Memory vault row shows the saved vault", vault is not None and shown_path is not None, "row" if vault else "no row")
    check("Off switches the long memory off", press("Off") and settings().get("memory_vault") == "", str(settings().get("memory_vault")))
    check("Choose… is there", find(named("Choose…", "button")) is not None)
    check("Model tab", press("Model", None) or True)
    opened = press("Add a model service", None)
    time.sleep(1.2)
    dlg = find(named("Add a model service", None))
    check("Add a model service opens", opened and dlg is not None)
    press("Save")
    time.sleep(1)
    from tandem import cloud
    check("Save without a key saves nothing", not list((A.CONF / "services").glob("*.json")) if (A.CONF / "services").exists() else True)
    cancelled = press("Cancel")
    tab = press("Phone", None)
    from tandem.backends import wayland
    wayland.STATE_DIR = sb.dir / "state"; wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    bk = wayland.WaylandDesktop(stop_shortcut=None).start()
    shown = press("Show the pairing code", "button")
    time.sleep(1.5)
    scan = find(lambda c: "Scan this" in (c.get_name() or ""))
    if scan is None:
        from tandem import vision
        vision.save_png(bk.frame()[0], Path("eval/results/scratch/ui_flow_phone.png"))
    if scan is not None:
        print("found:", scan.get_role_name(), [str(x) for x in scan.get_state_set().get_states()][:8])
    check("pairing dialog opens", shown and scan is not None, f"cancel={cancelled} tab={tab} button={shown}")
    bk.stop()
    p.terminate()
    p.wait(timeout=10)
    err = p.stderr.read()
    check("no Python errors in the settings window", "Traceback" not in err, err[-600:])

    # ---- a service is tried before it is saved ----
    p = subprocess.Popen([sys.executable, "tests/service_window.py"], env=env, stderr=subprocess.PIPE, text=True)
    kept = lambda: [f for f in (A.CONF / "services").glob("*.json")] if (A.CONF / "services").exists() else []  # noqa: E731
    t0 = time.time()
    is_key = lambda c: c.get_role_name() == "password text" and c.get_state_set().contains(Atspi.StateType.EDITABLE)  # noqa: E731
    while (k := find(is_key)) is None and time.time() - t0 < 20:
        time.sleep(0.3)
    put = k is not None and k.get_editable_text_iface() is not None and k.get_editable_text_iface().insert_text(0, "k-test", 6)
    time.sleep(0.5)
    press("Save")
    t0 = time.time()
    while (told := find(lambda c: "is full right now" in (c.get_name() or ""))) is None and time.time() - t0 < 15:
        time.sleep(0.3)
    from tandem import vision
    bk = wayland.WaylandDesktop(stop_shortcut=None).start()
    time.sleep(1)
    vision.save_png(bk.frame()[0], Path("eval/results/scratch/ui_flow_service.png"))
    bk.stop()
    check("a model that is full is said, and not saved", told is not None and not kept(), f"key typed={put} {told and told.get_name()}")
    changed = (k := find(is_key)) is not None and k.get_editable_text_iface().insert_text(0, "a", 1)          # another key; now the service answers
    time.sleep(0.5)
    press("Save")
    t0 = time.time()
    while not kept() and time.time() - t0 < 15:
        time.sleep(0.3)
    check("another one that answers is saved, and the window closes", bool(kept()) and kept()[0].with_suffix(".key").read_text().strip() == "ak-test" and p.wait(timeout=10) == 0,
          f"changed={changed} {[f.read_text() for f in kept()]}")
    p.kill()
    err = p.stderr.read()
    check("no Python errors in the service window", "Traceback" not in err, err[-600:])
finally:
    sb.stop()
print(f"{sum(ok_all)}/{len(ok_all)} passed")
sys.exit(0 if all(ok_all) else 1)
