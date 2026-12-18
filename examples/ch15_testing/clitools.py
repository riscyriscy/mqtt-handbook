"""Chapter 15: mosquitto_sub and mosquitto_pub as test instruments. Every command is printed with the port shown as $PORT."""
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
import mqttlab as m  # noqa: E402


def show(port, cmd):
    print("$ " + re.sub(r"\b%d\b" % port, "$PORT", cmd))


def run(port, cmd, timeout=10):
    show(port, cmd)
    r = subprocess.run(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=timeout)
    out = r.stdout.replace(str(port), "$PORT")
    print(out, end="" if out.endswith("\n") or not out else "\n")


with m.Broker() as b:
    p = b.port
    # A retained message, then a subscriber that arrives later and prints the fields of each message.
    run(p, f"mosquitto_pub -p {p} -t dev/d1/status -r -m online")
    run(p, f"mosquitto_sub -p {p} -t 'dev/#' -W 1 -F '%I retained=%r qos=%q %t %p'")
    # Several messages with a count limit and a timeout, so that the command ends by itself.
    sub = subprocess.Popen(f"mosquitto_sub -p {p} -t dev/d1/telemetry -C 3 -F '%t %p' ", shell=True, stdout=subprocess.PIPE, text=True)
    time.sleep(0.4)
    show(p, f"mosquitto_sub -p {p} -t dev/d1/telemetry -C 3 -F '%t %p'")
    for v in ("21.0", "21.1", "21.2"):
        subprocess.run(["mosquitto_pub", "-p", str(p), "-t", "dev/d1/telemetry", "-m", v])
    print(sub.communicate(timeout=5)[0], end="")
    # The packets of a publish, as the client library sees them.
    run(p, f"mosquitto_pub -d -p {p} -i d1 -q 1 -t dev/d1/telemetry -m 21.3")
    # An empty retained message clears a retained one.
    run(p, f"mosquitto_pub -p {p} -t dev/d1/status -r -n")
    run(p, f"mosquitto_sub -p {p} -t 'dev/#' -W 1 -F '%t %p'; echo \"exit status $?\"")
    # The broker log of the same session, the lines about the client named d1.
    print("$ grep d1 mosquitto.log")
    for l in open(b.log_path):
        if " d1" in l:
            print(l.rstrip().replace(str(p), "$PORT"))
