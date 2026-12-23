"""Chapter 9: the ESP-MQTT d1 client on the ESP-IDF linux target, run against a real Mosquitto broker through a proxy."""
import os
import re
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ESP_MQTT = os.environ.get("ESP_MQTT", os.path.join(HERE, "..", "..", "third_party", "esp-mqtt"))
OUT = os.environ.get("ESP_BUILD", os.path.join(HERE, "out_esp"))
os.makedirs(OUT, exist_ok=True)
print("$ build_esp.sh", flush=True)
subprocess.run(["sh", os.path.join(HERE, "build_esp.sh"), ESP_MQTT, OUT], check=True)


class Reader:
    def __init__(self, p, t0):
        self.lines, self.p, self.t0 = [], p, t0
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        for raw in self.p.stdout:
            l = re.sub(r"\x1b\[[0-9;]*m", "", raw).rstrip()
            if l and not re.match(r"[IWEDV] \(\d+\)", l):          # the log of ESP-IDF is left out
                self.lines.append((time.time() - self.t0, "esp", l))


def show(rows):
    for ts, name, l in sorted(rows):
        print(f"  {ts:5.1f} s  {name:<6}: {l}")


def readings(w):
    return " ".join(x.group(1) for x in (re.search(r'"t":([\d.]+)', l) for _, l in w.rows) if x)


b = m.Broker().start()
link = m.Proxy(b.port, port=18883)
t0 = time.time()
w = m.Watcher(b.port, ["dev/d1/#"], t0)
app = subprocess.Popen(["stdbuf", "-oL", os.path.join(OUT, "d1_esp.elf")], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True, bufsize=1)
ar = Reader(app, t0)


def command(payload):
    subprocess.run(["mosquitto_pub", "-p", str(b.port), "-q", "1", "-t", "dev/d1/cmd", "-m", payload], check=True)


print("\n== Connect, publish readings, take commands")
time.sleep(3.5)
command('{"op":"led","on":1}')
command("x" * 90)
time.sleep(1.0)
show(ar.lines + [(t, "watch", l) for t, l in w.rows if "status" in l or "cmd" in l and "xxx" not in l])
print("  telemetry payloads at the watcher:", readings(w))

print("\n== The link is down for 4 s: a command is published meanwhile")
n, k = len(ar.lines), len(w.rows)
t_down = time.time() - t0
link.down = True
link.cut()
time.sleep(1.0)
command('{"op":"led","on":0}')
time.sleep(3.0)
link.down = False
time.sleep(5.0)
print(f"  link down at {t_down:5.1f} s")
show(ar.lines[n:] + [(t, "watch", l) for t, l in w.rows[k:] if "status" in l])
print("  telemetry payloads at the watcher, the whole run:", readings(w))
app.kill()
w.close()
link.close()
b.close()
