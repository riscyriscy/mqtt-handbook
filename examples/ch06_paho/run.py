"""Chapter 6: the d1 client built on Paho MQTTPacket, run against a real Mosquitto broker."""
import os
import subprocess
import threading
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
t0 = time.time()


def stamp():
    return f"{time.time() - t0:5.1f} s"


class Reader:
    """Collect the lines of a process as they arrive, each with the time it arrived."""

    def __init__(self, p, name):
        self.p, self.name, self.lines = p, name, []
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        for l in self.p.stdout:
            self.lines.append((time.time() - t0, self.name, l.rstrip()))


def show(rows, skip="telemetry"):
    for ts, name, l in sorted(rows):
        if skip not in l:
            print(f"  {ts:5.1f} s  {name}: {l}")


b = m.Broker().start()
pr = m.Proxy(b.port)
sub = subprocess.Popen(["mosquitto_sub", "-p", str(b.port), "-v", "-t", "dev/d1/#", "-F", "%t %p"], stdout=subprocess.PIPE, text=True)
rs = Reader(sub, "sub")
time.sleep(0.4)
t0 = time.time()
d1 = subprocess.Popen([os.path.join(HERE, "d1_fast"), str(pr.port)], stdout=subprocess.PIPE, text=True, bufsize=1)
rd = Reader(d1, "d1 ")

print("== d1 connects, publishes telemetry, receives a command")
time.sleep(3.2)
subprocess.run(["mosquitto_pub", "-p", str(b.port), "-q", "1", "-t", "dev/d1/cmd", "-m", "led=on"])
time.sleep(1.2)
show(rd.lines + rs.lines, skip="@@")

print("\n== The link goes silent (half-open): the client notices after one keepalive")
print("keepalive 4 s: PINGREQ after 2 s of silence from the broker, give up after 4 s")
n = len(rd.lines)
t_hold = time.time() - t0
pr.hold = True
while not any("link lost" in l for _, _, l in rd.lines[n:]):
    time.sleep(0.05)
t_lost = time.time() - t0
pr.hold = False
time.sleep(3)
print(f"  silence began at {t_hold:5.1f} s, the client closed the link at {t_lost:5.1f} s")
show(rd.lines[n:])

print("\n== The broker restarts: the client reconnects")
n = len(rd.lines)
t_kill = time.time() - t0
b.kill9()
time.sleep(0.5)
b.start()
time.sleep(4)
print(f"  broker killed at {t_kill:5.1f} s")
show(rd.lines[n:])
d1.terminate()
sub.terminate()
pr.close()
b.close()
