"""Chapter 11: two clients with the same client identifier, each reconnecting automatically (libmosquitto d1agent)."""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
AGENT = os.path.join(HERE, "..", "ch07_libmosquitto", "d1agent")
subprocess.run(["cc", "-O2", "-o", AGENT, AGENT + ".c", "-lmosquitto"], check=True)
open("/tmp/d1_temp", "w").write("48300\n")

b = m.Broker().start()
env = dict(os.environ, D1_TEMP_FILE="/tmp/d1_temp", D1_WILL_DELAY="1")
agents = [subprocess.Popen([AGENT, "127.0.0.1", str(b.port), "1"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env) for _ in range(2)]
time.sleep(10)
for a in agents:
    a.kill()
    a.wait()
log = b.log()
opened = [l for l in log if l.startswith("New client connected") and " as d1 " in l]
taken = [l for l in log if "already connected, closing old connection" in l]
print("two d1agent processes, both with client identifier d1, running 10 s against one broker")
print(f"  connections accepted for d1: {len(opened)}")
print(f"  'already connected, closing old connection' lines: {len(taken)}")
print("  the first two of those lines:")
for l in taken[:2]:
    print("    " + l)
print(f"  session takeover happened every {10 / max(len(taken), 1):.1f} s on average, and each side lost its subscription state:")
print("  (both agents use a clean start, so every takeover is a new session)")
b.close()
