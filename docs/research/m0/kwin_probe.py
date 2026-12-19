import json, os, sys, tempfile, time
from gi.repository import Gio, GLib
XML = """<node><interface name='org.tandem.Probe'><method name='Report'><arg type='s' name='j' direction='in'/></method></interface></node>"""
got = []
def on_call(conn, sender, path, iface, method, params, inv):
    got.append((time.time(), params.unpack()[0])); inv.return_value(None)
bus = Gio.bus_get_sync(Gio.BusType.SESSION)
node = Gio.DBusNodeInfo.new_for_xml(XML)
bus.register_object("/", node.interfaces[0], on_call, None, None)
Gio.bus_own_name_on_connection(bus, "org.tandem.Probe", 0, None, None)
js = r"""
function rep(o){ callDBus("org.tandem.Probe","/","org.tandem.Probe","Report", JSON.stringify(o)); }
var ws = workspace.windowList().map(function(w){ return {c: w.caption, cls: w.resourceClass, pid: w.pid, g:[w.frameGeometry.x,w.frameGeometry.y,w.frameGeometry.width,w.frameGeometry.height], act: w===workspace.activeWindow, normal: w.normalWindow, min: w.minimized}; });
rep({kind:"windows", n: ws.length, ws: ws.filter(function(w){return w.normal;}), cursor:[workspace.cursorPos.x, workspace.cursorPos.y], hasCursorSignal: typeof workspace.cursorPosChanged, screens: workspace.screens.map(function(s){return [s.name, s.geometry.x,s.geometry.y,s.geometry.width,s.geometry.height, s.scale];})});
if (typeof workspace.cursorPosChanged !== "undefined") { workspace.cursorPosChanged.connect(function(){ rep({kind:"cursor", p:[workspace.cursorPos.x, workspace.cursorPos.y]}); }); }
"""
f = tempfile.NamedTemporaryFile("w", suffix=".js", delete=False); f.write(js); f.close()
kw = Gio.DBusProxy.new_sync(bus, 0, None, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", None)
kw.call_sync("unloadScript", GLib.Variant("(s)", ("tandem-probe",)), 0, -1, None)
sid = kw.call_sync("loadScript", GLib.Variant("(ss)", (f.name, "tandem-probe")), 0, -1, None).unpack()[0]
sp = Gio.DBusProxy.new_sync(bus, 0, None, "org.kde.KWin", f"/Scripting/Script{sid}", "org.kde.kwin.Script", None)
t0 = time.time(); sp.call_sync("run", None, 0, -1, None)
ctx = GLib.MainContext.default()
while time.time() - t0 < float(sys.argv[1] if len(sys.argv) > 1 else 3):
    ctx.iteration(False); time.sleep(0.005)
kw.call_sync("unloadScript", GLib.Variant("(s)", ("tandem-probe",)), 0, -1, None); os.unlink(f.name)
first = json.loads(got[0][1]) if got else None
print("first report after %.3fs" % (got[0][0] - t0) if got else "no report")
if first:
    print("screens", first["screens"], "cursor", first["cursor"], "cursorPosChanged:", first["hasCursorSignal"])
    for w in first["ws"]: print("  win", w["cls"], repr(w["c"][:50]), w["g"], "active" if w["act"] else "", "min" if w["min"] else "")
print("cursor events:", sum(1 for _, j in got if '"cursor"' in j))
