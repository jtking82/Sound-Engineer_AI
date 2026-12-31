# Checks whether the X32 takes fader, EQ and compressor changes. Run from the Sound-Engineer_AI folder:
#   .venv/bin/python tools/check_x32.py 5 32   (5 = the channel whose EQ you tried to change, 32 = a spare one to test on)
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # the project folder
from app.settings import load
from mixer.x32_client import X32Client
from mixer import x32_channels as xc
from mixer.x32_values import eq_gain_to_db, eq_freq_to_hz

look = int(sys.argv[1]) if len(sys.argv) > 1 else 1
test = int(sys.argv[2]) if len(sys.argv) > 2 else 32
host = os.environ.get("X32_HOST") or load().x32_host
port = int(os.environ.get("X32_PORT", "10023"))
c = X32Client(host, port)
print("Board at", host, ":", "answered" if c.connect() else "DID NOT ANSWER", c.info)

def val(addr):
    r = c.get(addr, 1.0)
    return None if r is None else r[0]

def ch(n, tail):
    return f"/ch/{n:02d}{tail}"

print(f"\nChannel {look} on the board right now (only read, nothing changed):")
print("  name:", val(ch(look, "/config/name")))
print("  EQ switch:", val(ch(look, "/eq/on")), "   compressor switch:", val(ch(look, "/dyn/on")), "  (1 = on, 0 = off)")
for b in range(1, 5):
    t, f, g = val(ch(look, f"/eq/{b}/type")), val(ch(look, f"/eq/{b}/f")), val(ch(look, f"/eq/{b}/g"))
    name = xc.EQ_TYPES[t] if isinstance(t, int) and 0 <= t < 6 else "?"
    print(f"  band {b}: {name}, " + (f"{eq_freq_to_hz(f):.0f} Hz, {eq_gain_to_db(g):+.2f} dB" if f is not None and g is not None else "no answer"))
thr = val(ch(look, "/dyn/thr"))
print("  compressor threshold:", "no answer" if thr is None else f"{xc.float_to_lin(thr, -60, 0):.1f} dB")

print(f"\nTest on channel {test}: each control is changed for half a second, then put back.")
for label, tail, new in [("fader", "/mix/fader", 0.5), ("EQ band 2 gain", "/eq/2/g", 0.6), ("compressor threshold", "/dyn/thr", 0.25)]:
    addr = ch(test, tail)
    before = val(addr)
    if before is None:
        print(f"  {label}: the board did not answer"); continue
    c.set(addr, float(new)); time.sleep(0.6)
    after = val(addr)
    took = after is not None and abs(float(after) - new) < 0.01
    print(f"  {label}: {'BOARD TOOK IT' if took else 'BOARD IGNORED IT'}  (was {float(before):.3f}, sent {new:.3f}, board says {after})")
    c.set(addr, float(before))
c.close()
