"""Chapter 7: the libmosquitto agent d1agent, run against a real Mosquitto broker."""
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
t0 = time.time()


class Reader:
    def __init__(self, p, name):
        self.p, self.name, self.lines = p, name, []
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        for l in self.p.stdout:
            self.lines.append((time.time() - t0, self.name, l.rstrip()))


def show(rows, skip=()):
    for ts, name, l in sorted(rows):
        if not any(s in l for s in skip):
            print(f"  {ts:5.1f} s  {name}: {l}")


def start_agent(port, env_extra=None, prefix=()):
    env = dict(os.environ, D1_TEMP_FILE=TEMP, D1_WILL_DELAY="3", D1_ID_FILE=ID_FILE, **(env_extra or {}))
    p = subprocess.Popen(list(prefix) + [os.path.join(HERE, "d1agent"), "127.0.0.1", str(port), "1"], stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, bufsize=1, env=env)
    return p, Reader(p, "d1agent")


def samples(rows):
    """The sample numbers of the telemetry in the rows, in the order of arrival."""
    return " ".join(re.search(r'"n":(\d+)', l).group(1) for _, _, l in rows if "telemetry" in l)


def watcher(port):
    """A raw MQTT 5 client subscribed to everything d1 does; returns a function that drains it with times."""
    c = m.RawClient(port)
    c.send(m.connect("watch", 60, True, version=5))
    c.recv_packet()
    c.send(m.subscribe(1, [("dev/d1/#", 1), ("resp/#", 1)], 5))
    c.recv_packet()
    rows = []

    def pump():
        while True:
            p = c.recv_packet(None)
            if not p:
                return
            if p[0] >> 4 == 3 and (p[0] >> 1) & 3 == 1:
                _, i = m.read_varint(p, 1)
                tl = int.from_bytes(p[i:i + 2], "big")
                c.send(m.ack(4, int.from_bytes(p[i + 2 + tl:i + 4 + tl], "big"), 5))
            rows.append((time.time() - t0, "watch", m.describe(p, 5)))
    threading.Thread(target=pump, daemon=True).start()
    return c, rows


subprocess.run(["cc", "-O2", "-Wall", "-Wextra", "-o", os.path.join(HERE, "d1agent"), os.path.join(HERE, "d1agent.c"), "-lmosquitto"], check=True)
TEMP = tempfile.mktemp()
open(TEMP, "w").write("48300\n")
ID_FILE = tempfile.mktemp()                 # where the agent keeps the last command identifier
b = m.Broker().start()
pr_link = m.Proxy(b.port)                 # the agent reaches the broker through this, so that the run can take the link down
w, wrows = watcher(b.port)
t0 = time.time()
wrows.clear()
agent, ar = start_agent(pr_link.port)

print("== Start, publish, receive a command with a response topic")
time.sleep(2.5)
req = m.connect("ctrl", 60, True, version=5)
c = m.RawClient(b.port)
c.send(req)
c.recv_packet()
pr = m.prop_str(0x08, "resp/ctrl") + m.prop_str(0x09, b"\x00\x2a")
c.send(m.publish("dev/d1/cmd", b'{"op":"led","on":1}', qos=1, pid=1, version=5, props=pr))
time.sleep(1)
show(ar.lines + wrows)
c.close()

print("\n== Resident memory and size of the agent")
pid = agent.pid
status = open(f"/proc/{pid}/status").read()
print("  " + [l for l in status.splitlines() if l.startswith("VmRSS")][0].replace("\t", " ") + ", "
      + [l for l in status.splitlines() if l.startswith("Threads")][0].replace("\t", " "))
print("  " + subprocess.run(f"ls -l {HERE}/d1agent /usr/lib/x86_64-linux-gnu/libmosquitto.so.2.0.18 2>/dev/null | awk '{{print $5, $9}}' | sed 's#{HERE}/##'", shell=True, capture_output=True, text=True).stdout.strip().replace("\n", "\n  "))

print("\n== The link is down for 4 s: a command is published meanwhile")
n_a, n_w = len(ar.lines), len(wrows)
tk = time.time() - t0
pr_link.down = True
pr_link.cut()
time.sleep(1)
subprocess.run(["mosquitto_pub", "-p", str(b.port), "-q", "1", "-t", "dev/d1/cmd", "-m", "led=off"])
rows_cmd = [(time.time() - t0, "-----", "led=off published while the link is down")]
time.sleep(3)
pr_link.down = False
time.sleep(4)
print(f"  link down at {tk:5.1f} s, up again at {tk + 4:5.1f} s")
show(rows_cmd + ar.lines[n_a:])
print("  sample numbers at the watcher:", samples(wrows[n_w:]))

print("\n== The broker stops for 4 s and comes back (SIGTERM, then start)")
n_a, n_w = len(ar.lines), len(wrows)
tk = time.time() - t0
b.stop()
time.sleep(4)
b.start()
w2, wrows2 = watcher(b.port)
time.sleep(0.01)
time.sleep(3.5)
print(f"  broker stopped at {tk:5.1f} s")
show(ar.lines[n_a:] + [r for r in wrows2 if "telemetry" not in r[2]], skip=())
print("  sample numbers at the second watcher:", samples(wrows2))
w2.close()

print("\n== The agent is killed (kill -9): the will arrives after the will delay of 3 s")
w3, wrows3 = watcher(b.port)
time.sleep(0.2)
wrows3.clear()
tk = time.time() - t0
agent.kill()
time.sleep(4.5)
print(f"  agent killed at {tk:5.1f} s")
show([r for r in wrows3 if "status" in r[2]])
w3.close()

print("\n== The agent is stopped with SIGTERM: it says goodbye itself, no will")
agent, ar = start_agent(pr_link.port)
time.sleep(1.5)
w4, wrows4 = watcher(b.port)
time.sleep(0.3)
wrows4.clear()
tk = time.time() - t0
agent.send_signal(signal.SIGTERM)
time.sleep(4.5)
print(f"  SIGTERM at {tk:5.1f} s, exit status {agent.poll()}")
show([r for r in wrows4 if "status" in r[2]])
w4.close()


def publish(port, topic, text, *extra):
    subprocess.run(["mosquitto_pub", "-p", str(port), "-q", "1", "-t", topic, "-m", text, *extra], check=True)


def stop(p):
    p.send_signal(signal.SIGTERM)
    p.wait(timeout=10)
    time.sleep(0.2)


print("\n== A retained configuration, and a command identifier that survives a restart")
publish(b.port, "dev/d1/cfg", "interval=2", "-r")
for run, commands in (("first run", ("41:reboot", "41:reboot", "40:reboot", "42:reboot")), ("after a restart", ("42:reboot", "43:reboot"))):
    agent, ar = start_agent(pr_link.port)
    time.sleep(1)
    for text in commands:
        print(f"  {run}: publish {text}")
        publish(b.port, "dev/d1/cmd", text)
        time.sleep(0.3)
    stop(agent)
    for _, _, l in ar.lines:
        print(f"    d1agent: {l}")
b.close()

print("\n== TLS with a client certificate")
CERTS = os.path.join(HERE, "..", "..", "tools", "certs.sh")
good, other = tempfile.mkdtemp(), tempfile.mkdtemp()
subprocess.run([CERTS, good, "d1"], check=True, capture_output=True)
subprocess.run([CERTS, other], check=True, capture_output=True)
tls_port = m.free_port()
b = m.Broker(extra=f"listener {tls_port} 127.0.0.1\ncafile {good}/ca.crt\ncertfile {good}/server.crt\nkeyfile {good}/server.key\n"
                   "require_certificate true\nuse_identity_as_username true", name="tls")
b.start()
files = {"D1_CERT": f"{good}/d1.crt", "D1_KEY": f"{good}/d1.key"}
for label, ca in (("the CA that signed the server", good), ("a different CA", other)):
    n = len(b.log())
    agent, ar = start_agent(tls_port, {"D1_CAFILE": f"{ca}/ca.crt", **files})
    time.sleep(1.5)
    stop(agent)
    print(f"  {label}:")
    for _, _, l in ar.lines[:3]:
        print(f"    d1agent: {l}")
    for l in b.log()[n:]:
        if "New client connected" in l:
            print("    broker: " + re.sub(r"^\d+: ", "", l))
b.close()

print("\n== Under valgrind: no leaks after a start, a command and a stop")
b = m.Broker().start()
env = dict(os.environ, D1_TEMP_FILE=TEMP, D1_WILL_DELAY="3", D1_ID_FILE=ID_FILE)
p = subprocess.Popen(["valgrind", "--leak-check=full", "--show-leak-kinds=all", "--error-exitcode=9", f"{HERE}/d1agent", "127.0.0.1", str(b.port), "1"],
                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
time.sleep(5)
p.send_signal(signal.SIGTERM)
out, err = p.communicate(timeout=30)
for l in err.splitlines():
    if any(k in l for k in ("HEAP SUMMARY", "in use at exit", "total heap usage", "All heap blocks", "ERROR SUMMARY", "definitely lost", "indirectly lost",
                            "possibly lost", "still reachable", "Invalid", "uninitialised")):
        print("  " + l.split("== ", 1)[1] if "== " in l else l)
print("  exit status", p.returncode)
b.close()
