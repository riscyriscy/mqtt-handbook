"""Chapter 1: a broker, three subscribers and some publishers, to show what the broker keeps and what it forwards."""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
import mqttlab as m  # noqa: E402


class Sub:
    def __init__(self, name, port, topic):
        self.name = name
        self.p = subprocess.Popen(["mosquitto_sub", "-p", str(port), "-t", topic, "-v", "-F", "%t %p"], stdout=subprocess.PIPE, text=True, bufsize=1)
        print(f"$ mosquitto_sub -t '{topic}' -v        # {name}")
        time.sleep(0.4)

    def lines(self):
        self.p.terminate()
        out = self.p.stdout.read().splitlines()
        self.p.wait()
        return out


def pub(port, topic, payload, retain=False):
    cmd = ["mosquitto_pub", "-p", str(port), "-t", topic, "-m", payload] + (["-r"] if retain else [])
    print(f"$ mosquitto_pub -t {topic} -m {payload}" + (" -r" if retain else ""))
    subprocess.run(cmd, check=True)


with m.Broker() as b:
    p = b.port
    a = Sub("A", p, "dev/+/telemetry")
    c = Sub("B", p, "dev/d1/cmd")
    pub(p, "dev/d1/telemetry", "21.5")
    pub(p, "dev/d2/telemetry", "19.0")
    pub(p, "dev/d3/debug", "nobody-listens")
    pub(p, "dev/d1/status", "online", retain=True)
    d = Sub("C, subscribed after the retained status was published", p, "dev/+/status")
    time.sleep(0.3)
    for s in (a, c, d):
        print(f"\nsubscriber {s.name} received:")
        for line in s.lines() or ["(nothing)"]:
            print("  " + line)
