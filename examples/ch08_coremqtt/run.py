"""Chapter 8: coreMQTT 5.0.2 in a FreeRTOS task (POSIX port), run against a real Mosquitto broker."""
import os
import re
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
KERNEL = os.environ.get("FREERTOS_KERNEL", os.path.join(HERE, "..", "..", "third_party", "FreeRTOS-Kernel"))
CORE = os.environ.get("COREMQTT", os.path.join(HERE, "..", "..", "third_party", "coreMQTT"))
OUT = os.path.join(HERE, "out")
subprocess.run(["bash", os.path.join(HERE, "build.sh"), KERNEL, CORE, OUT], check=True)
t0 = time.time()


class Reader:
    def __init__(self, p, name):
        self.lines = []
        self.name = name
        self.p = p
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        for l in self.p.stdout:
            self.lines.append((time.time() - t0, self.name, l.rstrip()))


def show(rows):
    for ts, name, l in sorted(rows):
        print(f"  {ts:5.1f} s  {name}: {l}")


b = m.Broker().start()
link = m.Proxy(b.port)                      # the task reaches the broker through this, so that the run can take the link down
t0 = time.time()
w = m.Watcher(b.port, ["dev/d1/#", "resp/#"], t0)
app = subprocess.Popen([os.path.join(OUT, "mqtt_host"), str(link.port)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
ar = Reader(app, "task ")
print("== Connect, publish readings, answer a command")
time.sleep(2.5)
c = m.RawClient(b.port)
c.send(m.connect("ctrl", 60, True, version=5)); c.recv_packet()
pr = m.prop_str(0x08, "resp/ctrl") + m.prop_str(0x09, b"\x00\x2a")
c.send(m.publish("dev/d1/cmd", b'{"op":"led","on":1}', qos=1, pid=1, version=5, props=pr))
time.sleep(1.5)
show(ar.lines + [(t, "watch", l) for t, l in w.rows if "status" in l or "cmd" in l or "resp" in l or "telemetry" in l][:7])
c.close()

print("\n== A command without a Response Topic")
n = len(ar.lines)
c = m.RawClient(b.port)
c.send(m.connect("ctrl", 60, True, version=5)); c.recv_packet()
c.send(m.publish("dev/d1/cmd", b'{"op":"noop"}', qos=1, pid=1, version=5))
time.sleep(1.2)
show(ar.lines[n:])
c.close()

print("\n== The link is down for 4 s: a command is published meanwhile")
n, n_w = len(ar.lines), len(w.rows)
tk = time.time() - t0
link.down = True
link.cut()
time.sleep(1)
subprocess.run(["mosquitto_pub", "-p", str(b.port), "-q", "1", "-t", "dev/d1/cmd", "-m", '{"op":"led","on":0}'])
time.sleep(3)
link.down = False
time.sleep(5)
print(f"  link down at {tk:5.1f} s, up again at {tk + 4:5.1f} s")
show(ar.lines[n:])
print("  telemetry at the watcher:", " ".join(re.search(r'"t":(\d+\.\d)', l).group(1) for _, l in w.rows[n_w:] if "telemetry" in l))

print("\n== The broker goes away for 6 s: readings queue up, the task backs off, then reconnects")
n = len(ar.lines)
tk = time.time() - t0
b.stop()
time.sleep(6)
b.start()
w2 = m.Watcher(b.port, ["dev/d1/#"], t0, client_id="watch2")
time.sleep(13)                              # the delay has grown: the earlier session lasted less than a minute
print(f"  broker stopped at {tk:5.1f} s")
show(ar.lines[n:])
seen = [re.search(r"payload=b'(\{.*?\})'", l).group(1) for _, l in w2.rows if "telemetry" in l]
print(f"  readings that reached the second watcher: {len(seen)}: " + " ".join(re.sub(r'\D*(\d+\.\d).*', r'\1', x) for x in seen))
app.terminate()
w.close()
w2.close()
b.close()
