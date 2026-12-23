"""Chapter 5: a broker for the bench. Each section runs the real mosquitto programs and prints what they print."""
import os
import re
import shlex
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402


def sh(cmd, timeout=10, show=True):
    if show:
        print("$ " + re.sub(r"-p \d+", "-p $PORT", re.sub(r"/tmp/broker-\w+", "$DIR", cmd)))
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
    out = (r.stdout + r.stderr).rstrip()
    if out and show:
        print(out.replace(re.search(r"/tmp/broker-\w+", cmd).group(0), "$DIR") if re.search(r"/tmp/broker-\w+", cmd) else out)
    return out


def listen(args):
    """Start mosquitto_sub with the given argument string; read what it printed with finish()."""
    return subprocess.Popen(["mosquitto_sub"] + shlex.split(args), stdout=subprocess.PIPE, text=True)


def finish(p):
    p.terminate()
    return p.communicate()[0].rstrip()


def section(t):
    print(f"\n== {t}")


def wait_for(path_fn, text, secs=5):
    t = time.time()
    while time.time() - t < secs:
        if any(text in l for l in path_fn()):
            return True
        time.sleep(0.05)
    return False


section("Versions")
sh("mosquitto -h | head -1")
sh("mosquitto_pub --help | head -1")

section("A broker that listens on one port, anonymous")
b = m.Broker().start()
print("--- mosquitto.conf")
print(open(b.conf_path).read().rstrip().replace(b.dir, "$DIR"))
print("---")
sub = listen(f"-p {b.port} -t 'dev/+/temp' -v")
time.sleep(0.4)
sh(f"mosquitto_pub -p {b.port} -t dev/d1/temp -m 21.5")
sh(f"mosquitto_pub -p {b.port} -t dev/d2/temp -m 19.0")
time.sleep(0.3)
print("mosquitto_sub printed:")
print(finish(sub))
b.close()

section("Users and an access list")
b = m.Broker(extra="allow_anonymous false\npassword_file {dir}/passwd\nacl_file {dir}/acl")
b.write("passwd", "")
os.chmod(b.dir + "/passwd", 0o700)
sh(f"mosquitto_passwd -b {b.dir}/passwd d1 secret1")
sh(f"mosquitto_passwd -b {b.dir}/passwd d2 secret2")
sh(f"mosquitto_passwd -b {b.dir}/passwd ops opspw")
sh(f"sed -E 's/(\\$7\\$[0-9]+\\$[^$]{{6}})[^ ]*/\\1.../' {b.dir}/passwd")
b.write("acl", "pattern readwrite dev/%u/#\npattern write resp/#\nuser ops\ntopic read dev/#\ntopic read resp/#\ntopic write dev/+/cmd\ntopic write dev/+/cfg\n")
print("--- acl")
print(open(b.dir + "/acl").read().rstrip())
print("---")
b.start()
sh(f"mosquitto_pub -p {b.port} -t dev/d1/temp -m 1")
sh(f"mosquitto_pub -p {b.port} -u d1 -P wrong -t dev/d1/temp -m 1")
sh(f"mosquitto_pub -p {b.port} -V mqttv5 -u d1 -P wrong -t dev/d1/temp -m 1")
sub = listen(f"-p {b.port} -u ops -P opspw -t 'dev/+/temp' -t 'resp/#' -v")
dev = listen(f"-p {b.port} -u d1 -P secret1 -t dev/d1/cmd -v")
time.sleep(0.4)
sh(f"mosquitto_pub -p {b.port} -u d1 -P secret1 -t dev/d1/temp -m 21.5")
sh(f"mosquitto_pub -p {b.port} -u d1 -P secret1 -t dev/d2/temp -m 99")
sh(f"mosquitto_pub -p {b.port} -u ops -P opspw -t dev/d1/cmd -m led=on -q 1")
sh(f"mosquitto_pub -p {b.port} -u d1 -P secret1 -t resp/ctrl -m ok -q 1")
time.sleep(0.4)
print("ops subscriber printed:")
print(finish(sub))
print("d1 subscriber printed:")
print(finish(dev))
print("broker log lines about the denied PUBLISH and the failed logins:")
for l in b.log():
    if "Denied" in l or "not authorised" in l or "unauthorised" in l.lower():
        print("  " + l)
b.close()

section("Persistence: what survives a restart")
for label, how in (("clean stop (SIGTERM)", "stop"), ("kill -9 right after the publish", "kill"), ("kill -9 after autosave", "kill-late")):
    b = m.Broker(extra="autosave_interval 1", persistence=True).start()
    sh(f"mosquitto_pub -p {b.port} -t keep/ret -r -m state-on", show=False)
    sh(f"mosquitto_sub -p {b.port} -i keeper -c -q 1 -t keep/q -W 1 >/dev/null 2>&1", show=False)
    sh(f"mosquitto_pub -p {b.port} -t keep/q -q 1 -m queued", show=False)
    if how == "stop":
        b.stop()
    elif how == "kill":
        b.kill9()
    else:
        time.sleep(2.5)
        b.kill9()
    b.start()
    ret = sh(f"mosquitto_sub -p {b.port} -t keep/ret -W 1 2>/dev/null", show=False)
    q = sh(f"mosquitto_sub -p {b.port} -i keeper -c -q 1 -t keep/q -W 1 2>/dev/null", show=False)
    print(f"  {label}: retained message after restart: {ret or '(none)'}; queued QoS 1 message for the offline session: {q or '(none)'}")
    b.close()

section("The $SYS topics")
b = m.Broker(extra="sys_interval 2").start()
sub = subprocess.Popen(["mosquitto_sub", "-p", str(b.port), "-i", "watcher", "-t", "keep/x", "-q", "1"], stdout=subprocess.DEVNULL)
time.sleep(0.5)
for i in range(5):
    sh(f"mosquitto_pub -p {b.port} -t keep/x -m {i} -r", show=False)
time.sleep(2.5)
sh(f"mosquitto_sub -p {b.port} -t '$SYS/broker/version' -t '$SYS/broker/clients/connected' -t '$SYS/broker/clients/total' "
   f"-t '$SYS/broker/messages/received' -t '$SYS/broker/messages/sent' "
   f"-t '$SYS/broker/subscriptions/count' -t '$SYS/broker/bytes/received' -t '$SYS/broker/bytes/sent' -v -C 8 -W 3 2>&1")
sub.terminate()
b.close()

section("A bridge: two brokers, one connection between them")
a = m.Broker(name="site").start()
c = m.Broker(extra="", name="cloud").start()
a.stop()
a.extra = "\n".join([
    "connection to-cloud",
    f"address 127.0.0.1:{c.port}",
    "topic dev/+/telemetry out 1",        # from the site to the cloud
    "topic dev/+/status out 1",
    "topic resp/# out 1",
    "topic dev/+/cmd in 1",               # from the cloud to the site
    "topic dev/+/cfg in 1",
    "bridge_protocol_version mqttv311",
    "try_private false",
    "restart_timeout 1"])
a.start()
time.sleep(1)
print("site broker log:")
for l in a.log():
    if "bridge" in l.lower() or "to-cloud" in l:
        print("  " + l.replace(str(c.port), "CLOUDPORT"))
sub = listen(f"-p {c.port} -t 'dev/#' -v")
sub2 = listen(f"-p {a.port} -t 'dev/+/cmd' -v")
sub3 = listen(f"-p {a.port} -t 'dev/#' -v")
time.sleep(0.5)
sh(f"mosquitto_pub -p {a.port} -t dev/d1/telemetry -m 21.5 -q 1", show=False)
sh(f"mosquitto_pub -p {c.port} -t dev/d1/cmd -m reboot -q 1", show=False)
sh(f"mosquitto_pub -p {c.port} -t dev/cloudside/telemetry -m 99 -q 1", show=False)
time.sleep(0.5)
print("subscriber at the cloud broker (dev/#):", finish(sub).replace("\n", " | "))
print("subscriber at the site broker (dev/+/cmd):", finish(sub2).replace("\n", " | "))
print("subscriber at the site broker (dev/#):", finish(sub3).replace("\n", " | "))
a.close(); c.close()

section("What the broker logs about a client that stops answering")
b = m.Broker().start()
pr = m.Proxy(b.port)
c = m.RawClient(pr.port)
c.send(m.connect("quiet", 2, True))
c.recv_packet()
pr.hold = True
time.sleep(7)
for l in b.log():
    if "quiet" in l:
        print("  " + l)
c.close(); pr.close(); b.close()

section("Connection limits")
b = m.Broker(extra="max_connections 3\nmax_keepalive 30\nmessage_size_limit 100").start()
cs = []
for i in range(4):
    c = m.RawClient(b.port)
    c.send(m.connect(f"l{i}", 10, True))
    r = c.recv_packet(1)
    print(f"  client {i}: " + (m.describe(r) if r else "connection closed by the broker, no CONNACK"))
    cs.append(c)
for c in cs:
    c.close()
c = m.RawClient(b.port)
c.send(m.connect("k", 300, True, version=5))
print("  v5 client asking keepalive 300, max_keepalive 30: " + m.describe(c.recv_packet(), 5))
c.send(m.publish("big", b"x" * 200, version=5))
time.sleep(0.3)
print("  after a 200 byte payload with message_size_limit 100:", "connection open" if c.recv_packet(0.3) is None else "got a packet")
for l in b.log():
    if "k" == l.split()[-1] or "too large" in l.lower() or "size" in l.lower():
        print("  log: " + l)
b.close()
