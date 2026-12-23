"""Chapter 14: Sparkplug B device-level messages and the host application STATE topic on a real broker.
DBIRTH, DDATA and DDEATH carry a device id in the topic. The host publishes a retained STATE message and
registers an offline STATE message as its will. A Rebirth command (NCMD with the metric 'Node Control/Rebirth')
asks the node to publish its NBIRTH again. Payloads are encoded and decoded by protoc with sparkplug_b.proto."""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

PROTO = os.environ.get("SPARKPLUG_PROTO", os.path.join(os.path.dirname(__file__), "..", "..", "third_party", "tahu", "sparkplug_b", "sparkplug_b.proto"))
MSG = "org.eclipse.tahu.protobuf.Payload"
TS = 1767225600000


def encode(text):
    return subprocess.run(["protoc", f"--proto_path={os.path.dirname(PROTO)}", f"--encode={MSG}", PROTO], input=text.encode(), capture_output=True, check=True).stdout


def decode(raw):
    return subprocess.run(["protoc", f"--proto_path={os.path.dirname(PROTO)}", f"--decode={MSG}", PROTO], input=raw, capture_output=True, check=True).stdout.decode()


def topic_payload(p):
    _, i = m.read_varint(p, 1)
    tl = int.from_bytes(p[i:i + 2], "big")
    topic = p[i + 2:i + 2 + tl].decode()
    j = i + 2 + tl + (2 if (p[0] >> 1) & 3 else 0)
    return topic, p[j:], p[0] & 1


def drain(c, label, t=0.5):
    out = []
    while True:
        p = c.recv_packet(t)
        if not p:
            return out
        if p[0] >> 4 == 3:
            topic, body, retain = topic_payload(p)
            out.append((topic, body, retain))
            print(f"  {label}: {topic}  {len(body)} bytes  retain={retain}")


ndeath = encode(f"timestamp: {TS}\nmetrics {{ name: 'bdSeq' timestamp: {TS} datatype: 8 long_value: 0 }}")
nbirth = lambda bd, seq: encode(f"timestamp: {TS} seq: {seq}\nmetrics {{ name: 'bdSeq' timestamp: {TS} datatype: 8 long_value: {bd} }}\nmetrics {{ name: 'Node Control/Rebirth' timestamp: {TS} datatype: 11 boolean_value: false }}")
dbirth = encode(f"timestamp: {TS} seq: 1\nmetrics {{ name: 'Temperature' timestamp: {TS} datatype: 10 double_value: 21.5 }}\nmetrics {{ name: 'Humidity' timestamp: {TS} datatype: 5 int_value: 40 }}")
ddata = encode(f"timestamp: {TS + 10000} seq: 2\nmetrics {{ name: 'Temperature' timestamp: {TS + 10000} datatype: 10 double_value: 21.6 }}")
ddeath = encode(f"timestamp: {TS + 20000} seq: 3")
ncmd = encode(f"timestamp: {TS + 30000}\nmetrics {{ name: 'Node Control/Rebirth' timestamp: {TS + 30000} datatype: 11 boolean_value: true }}")
state_on = json.dumps({"online": True, "timestamp": TS}, separators=(",", ":")).encode()
state_off = json.dumps({"online": False, "timestamp": TS}, separators=(",", ":")).encode()

with m.Broker() as b:
    # the host application: retained STATE online, will STATE offline
    host = m.RawClient(b.port)
    host.send(m.connect("scada", 60, True, will=("spBv1.0/STATE/scada", state_off, 1, True)))
    host.recv_packet()
    host.send(m.publish("spBv1.0/STATE/scada", state_on, qos=1, retain=True, pid=1))
    host.recv_packet()
    host.send(m.subscribe(2, [("spBv1.0/Plant1/#", 0)]))
    host.recv_packet()

    # a node that starts later learns the host state from the retained message
    node = m.RawClient(b.port)
    node.send(m.connect("node1", 60, True, will=("spBv1.0/Plant1/NDEATH/node1", ndeath, 1, False)))
    node.recv_packet()
    node.send(m.subscribe(1, [("spBv1.0/STATE/scada", 1), ("spBv1.0/Plant1/NCMD/node1", 0)]))
    node.recv_packet()
    print("the node subscribes to the STATE topic and its NCMD topic")
    st = drain(node, "node sees", 0.5)
    print("  STATE payload: " + st[0][1].decode())

    print("\nthe node publishes NBIRTH, DBIRTH, DDATA, DDEATH")
    node.send(m.publish("spBv1.0/Plant1/NBIRTH/node1", nbirth(0, 0), qos=0))
    node.send(m.publish("spBv1.0/Plant1/DBIRTH/node1/sensor7", dbirth, qos=0))
    node.send(m.publish("spBv1.0/Plant1/DDATA/node1/sensor7", ddata, qos=0))
    node.send(m.publish("spBv1.0/Plant1/DDEATH/node1/sensor7", ddeath, qos=0))
    drain(host, "host sees")

    print("\nthe host sends NCMD with Node Control/Rebirth true")
    host.send(m.publish("spBv1.0/Plant1/NCMD/node1", ncmd, qos=0))
    got = drain(node, "node sees")
    print("  decoded: " + decode(got[0][1]).strip().replace("\n", " ").replace("  ", " "))
    print("the node answers with NBIRTH and DBIRTH again")
    node.send(m.publish("spBv1.0/Plant1/NBIRTH/node1", nbirth(0, 0), qos=0))
    node.send(m.publish("spBv1.0/Plant1/DBIRTH/node1/sensor7", dbirth, qos=0))
    drain(host, "host sees")

    print("\nthe host's socket closes without a DISCONNECT")
    host.sock.close()
    got = drain(node, "node sees", 2)
    print("  STATE payload: " + got[0][1].decode())
