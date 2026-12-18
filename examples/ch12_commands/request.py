"""Chapter 12: request and response with MQTT 5 against the libmosquitto agent: round trip times, the race with the
response subscription, and what the PUBACK tells the operator about the device."""
import os
import statistics
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "ch07_libmosquitto", "d1agent.c")
open("/tmp/d1_temp", "w").write("48300\n")
V = 5


def build(name, *defs):
    out = os.path.join(tempfile.gettempdir(), name)
    subprocess.run(["cc", "-O2", *defs, "-o", out, SRC, "-lmosquitto"], check=True)
    return out


def pid_and_topic(p):
    _, i = m.read_varint(p, 1)
    tl = int.from_bytes(p[i:i + 2], "big")
    return p[i + 2:i + 2 + tl].decode(), int.from_bytes(p[i + 2 + tl:i + 4 + tl], "big")


def requester(port, cid="ctrl"):
    c = m.RawClient(port)
    c.send(m.connect(cid, 60, True, version=V))
    c.recv_packet()
    return c


def rtt_run(binary, label, n=100, qos=1, extra=""):
    bb = m.Broker(extra=extra).start()
    ag = subprocess.Popen([binary, "127.0.0.1", str(bb.port), "30"], stdout=subprocess.DEVNULL, env=dict(os.environ, D1_TEMP_FILE="/tmp/d1_temp", D1_WILL_DELAY="1"))
    time.sleep(1)
    cc = requester(bb.port, "rtt")
    cc.send(m.subscribe(1, [("resp/ctrl", 1)], V))
    cc.recv_packet()
    times = []
    for k in range(n):
        pr_ = m.prop_str(0x08, "resp/ctrl") + m.prop_str(0x09, k.to_bytes(4, "big"))
        t_ = time.perf_counter()
        cc.send(m.publish("dev/d1/cmd", b'{"op":"ping"}', qos=qos, pid=k + 1 if qos else 0, version=V, props=pr_))
        while True:
            p_ = cc.recv_packet(2)
            if p_ is None or p_[0] >> 4 == 3:
                break
        if p_ is None:
            break
        times.append((time.perf_counter() - t_) * 1000)
        if (p_[0] >> 1) & 3:
            cc.send(m.ack(4, pid_and_topic(p_)[1], V))
    times.sort()
    print(f"  {label:<52} median {statistics.median(times):6.2f} ms, 99th percentile {times[int(len(times) * 0.99)]:6.2f} ms")
    ag.kill(); ag.wait(); cc.close(); bb.close()


print("== Round trip of a request, 100 requests, one after another, for three builds of the agent, two request QoS levels and two broker settings")
rtt_run(build("d1agent_a", "-DD1_NODELAY=0", "-DD1_REPLY_QOS=1"), "TCP_NODELAY off, request QoS 1, reply QoS 1")
rtt_run(build("d1agent_b", "-DD1_NODELAY=1", "-DD1_REPLY_QOS=1"), "TCP_NODELAY on, request QoS 1, reply QoS 1")
rtt_run(build("d1agent_c", "-DD1_NODELAY=1", "-DD1_REPLY_QOS=0"), "TCP_NODELAY on, request QoS 1, reply QoS 0")
rtt_run(build("d1agent_b", "-DD1_NODELAY=1", "-DD1_REPLY_QOS=1"), "TCP_NODELAY on, request QoS 0, reply QoS 1", qos=0)
rtt_run(build("d1agent_c", "-DD1_NODELAY=1", "-DD1_REPLY_QOS=0"), "TCP_NODELAY on, request QoS 0, reply QoS 0", qos=0)
rtt_run(build("d1agent_b", "-DD1_NODELAY=1", "-DD1_REPLY_QOS=1"), "as the second line, broker with set_tcp_nodelay true", extra="set_tcp_nodelay true")
rtt_run(build("d1agent_a", "-DD1_NODELAY=0", "-DD1_REPLY_QOS=1"), "TCP_NODELAY off, broker with set_tcp_nodelay true", extra="set_tcp_nodelay true")
print()

b = m.Broker().start()
env = dict(os.environ, D1_TEMP_FILE="/tmp/d1_temp", D1_WILL_DELAY="1")
AGENT = build("d1agent_main")
agent = subprocess.Popen([AGENT, "127.0.0.1", str(b.port), "30"], stdout=subprocess.DEVNULL, env=env)
time.sleep(1)

print("== 200 requests with the default build (TCP_NODELAY on, reply QoS 1), one at a time: PUBLISH with Response Topic and Correlation Data, wait for the reply")
c = requester(b.port)
c.send(m.subscribe(1, [("resp/ctrl", 1)], V))
c.recv_packet()
rtt = []
mismatch = 0
for n in range(200):
    corr = n.to_bytes(4, "big")
    pr = m.prop_str(0x08, "resp/ctrl") + m.prop_str(0x09, corr)
    t = time.perf_counter()
    c.send(m.publish("dev/d1/cmd", b'{"op":"ping"}', qos=1, pid=n + 1, version=V, props=pr))
    got_reply = False
    while not got_reply:
        p = c.recv_packet(2)
        if p is None:
            break
        if p[0] >> 4 == 3:
            rtt.append((time.perf_counter() - t) * 1000)
            if corr.hex() not in m.describe(p, V):
                mismatch += 1
            topic, pid = pid_and_topic(p)
            c.send(m.ack(4, pid, V))
            got_reply = True
rtt.sort()
print(f"  replies {len(rtt)} of 200, correlation mismatches {mismatch}")
print(f"  round trip: median {statistics.median(rtt):.2f} ms, 99th percentile {rtt[int(len(rtt) * 0.99)]:.2f} ms, worst {rtt[-1]:.2f} ms")

print("\n== The reply is lost if the requester is not yet subscribed to the response topic")
c2 = requester(b.port, "ctrl2")
pr = m.prop_str(0x08, "resp/ctrl2") + m.prop_str(0x09, b"\x00\x00\x00\x01")
c2.send(m.publish("dev/d1/cmd", b'{"op":"ping"}', qos=1, pid=1, version=V, props=pr))
time.sleep(0.5)
c2.send(m.subscribe(2, [("resp/ctrl2", 1)], V))
got = [m.describe(p, V) for p in iter(lambda: c2.recv_packet(0.5), None)]
print("  packets after subscribing late:", [g.split()[0] for g in got])
c2.send(m.disconnect(V)); c2.close()

print("\n== What the PUBACK tells the operator (MQTT 5 reason code)")
c3 = requester(b.port, "ctrl3")
c3.send(m.publish("dev/d1/cmd", b"x", qos=1, pid=1, version=V))
print("  device connected:                     " + m.describe(c3.recv_packet(), V))
agent.kill(); agent.wait()
time.sleep(0.3)
c3.send(m.publish("dev/d1/cmd", b"x", qos=1, pid=2, version=V))
print("  device gone, session kept (expiry 300 s): " + m.describe(c3.recv_packet(), V))
c3.send(m.publish("dev/never-seen/cmd", b"x", qos=1, pid=3, version=V))
print("  a device that has no session:         " + m.describe(c3.recv_packet(), V))
c3.close()
b.close()
