"""Chapter 12: where the 44 ms of a QoS 1 request go. A logging proxy sits on the connection of the requester, and the
packets of three requests are listed with the time each crossed it. Request QoS 1, reply QoS 0."""
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "ch07_libmosquitto", "d1agent.c")
exe = os.path.join(tempfile.gettempdir(), "d1agent_nagle")
subprocess.run(["cc", "-O2", "-DD1_NODELAY=1", "-DD1_REPLY_QOS=0", "-o", exe, SRC, "-lmosquitto"], check=True)
open("/tmp/d1_temp", "w").write("48300\n")


def what(b):
    t = b[0] >> 4
    name = {3: "PUBLISH", 4: "PUBACK", 2: "CONNACK", 9: "SUBACK"}.get(t, str(t))
    return f"{name} QoS {(b[0] >> 1) & 3}" if t == 3 else name


b = m.Broker().start()
agent = subprocess.Popen([exe, "127.0.0.1", str(b.port), "30"], stdout=subprocess.DEVNULL, env=dict(os.environ, D1_TEMP_FILE="/tmp/d1_temp", D1_WILL_DELAY="1"))
time.sleep(1)
px = m.Proxy(b.port)
c = m.RawClient(px.port)
c.send(m.connect("ctrl", 60, True, version=5))
c.recv_packet()
c.send(m.subscribe(1, [("resp/ctrl", 0)], 5))
c.recv_packet()
px.log.clear()
for n in range(3):
    pr = m.prop_str(0x08, "resp/ctrl") + m.prop_str(0x09, n.to_bytes(2, "big"))
    c.send(m.publish("dev/d1/cmd", b'{"op":"ping"}', qos=1, pid=n + 1, version=5, props=pr))
    while True:
        p = c.recv_packet(1)
        if p and p[0] >> 4 == 3:
            break
time.sleep(0.2)
base = px.log[0][0]
print("packets on the connection of the requester, time in ms from the first request (C>B: requester to broker)")
for t, d, data in px.log:
    # a segment can hold two MQTT packets: list both
    parts, i = [], 0
    while i < len(data):
        n, j = m.read_varint(data, i + 1)
        parts.append(what(data[i:]))
        i = j + n
    print(f"{(t - base) * 1000:7.1f} ms  {d}  {' + '.join(parts)}")
agent.kill()
b.close()
