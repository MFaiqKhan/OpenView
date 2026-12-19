"""M0: portal screen stream + input on the real KDE Wayland desktop. Tiny pointer moves only."""
import json, sys, time, statistics as st
sys.path.insert(0, ".")
from tandem.backends.wayland import WaylandDesktop
t0 = time.time()
d = WaylandDesktop(frame_width=1280, fps=15).start()
print(f"session ready in {time.time()-t0:.1f}s, stream {d.stream_size}, frame {d.frame_size}", flush=True)
# frame rate over 3 s
seen = set(); t = time.time()
while time.time() - t < 3:
    f, ts = d.frame(); seen.add(ts); time.sleep(0.01)
f, ts = d.frame()
print(f"frames in 3 s: {len(seen)} ({len(seen)/3:.1f}/s while the screen changes; static screens resend every 0.5 s); frame mean {f.mean():.0f}", flush=True)
time.sleep(0.5)
print("windows seen by the KWin script:", len(d.windows()), "| cursor", d.cursor(), flush=True)
# pointer: 10 tiny moves, measure portal call time and time until KWin reports the move
x0, y0 = d.cursor(); calls = []; seen_lat = []
for i in range(10):
    tx, ty = (x0 + 20, y0) if i % 2 == 0 else (x0, y0)
    n = len(d._cursor_events); t = time.time(); d.move(tx, ty); calls.append(time.time() - t)
    while time.time() - t < 1 and not any(abs(x-tx) < 2 and abs(y-ty) < 2 for _, x, y in d._cursor_events[n:]): time.sleep(0.001)
    hit = [ts for ts, x, y in d._cursor_events[n:] if abs(x-tx) < 2 and abs(y-ty) < 2]
    if hit: seen_lat.append(hit[0] - t)
    time.sleep(0.15)
d.move(x0, y0)
print(f"pointer move call: median {1000*st.median(calls):.1f} ms, max {1000*max(calls):.1f} ms", flush=True)
print(f"move -> KWin cursor event: {len(seen_lat)}/10 seen, median {1000*st.median(seen_lat):.1f} ms" if seen_lat else "no cursor events", flush=True)
print("own moves counted as the user's?", d.user_moved_since(t0 + 0.01))
d.stop()
