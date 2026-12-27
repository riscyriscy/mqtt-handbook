"""Chapter 9: the Zephyr d1 client on native_sim, run against a real Mosquitto broker on 127.0.0.1:18883."""
import os
import re
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ZEPHYR = os.environ.get("ZEPHYR_BASE", os.path.join(HERE, "..", "..", "third_party", "zephyr"))
OUT = os.path.join(HERE, "out_zephyr")
print("$ build_zephyr.sh", flush=True)
subprocess.run(["sh", os.path.join(HERE, "build_zephyr.sh"), ZEPHYR, OUT], check=True)
t0 = time.time()


class Reader:
    def __init__(self, p, name):
        self.lines, self.name, self.p = [], name, p
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        for l in self.p.stdout:
            self.lines.append((time.time() - t0, self.name, l.rstrip()))


def show(rows):
    for ts, name, l in sorted(rows):
        print(f"  {ts:5.1f} s  {name}: {l}")


b = m.Broker(port=18883).start()
t0 = time.time()
w = m.Watcher(b.port, ["dev/d1/#", "resp/#"], t0)
app = subprocess.Popen([os.path.join(OUT, "zephyr", "zephyr.exe"), "-rt", "-no-color"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True, bufsize=1)
ar = Reader(app, "zephyr")
print("\n== Connect, publish readings, answer a command")
time.sleep(3.5)
c = m.RawClient(b.port)
c.send(m.connect("ctrl", 60, True, version=5)); c.recv_packet()
pr = m.prop_str(0x08, "resp/ctrl") + m.prop_str(0x09, b"\x00\x2a")
c.send(m.publish("dev/d1/cmd", b'{"op":"led","on":1}', qos=1, pid=1, version=5, props=pr))
time.sleep(1.5)
show(ar.lines + [(t, "watch ", l) for t, l in w.rows if "telemetry" not in l or "21.0" in l or "21.1" in l])
print("  telemetry payloads at the watcher:", " ".join(re.search(r"b'\{\"t\":([\d.]+)\}'", l).group(1) for _, l in w.rows if "telemetry" in l))
c.close()

print("\n== The broker goes away for 4 s")
n = len(ar.lines)
tk = time.time() - t0
b.stop()
time.sleep(4)
b.start()
w2 = m.Watcher(b.port, ["dev/d1/#"], t0, client_id="watch2")
time.sleep(8)
print(f"  broker stopped at {tk:5.1f} s")
show(ar.lines[n:] + [(t, "watch2", l) for t, l in w2.rows if "status" in l])
print("  telemetry payloads at the second watcher:", " ".join(re.search(r"b'\{\"t\":([\d.]+)\}'", l).group(1) for _, l in w2.rows if "telemetry" in l))
app.terminate()
w.close(); w2.close(); b.close()
