"""Chapter 14: Sparkplug B topics and payloads on a real broker. The payload is the Protocol Buffers message of the
Eclipse Tahu project (sparkplug_b.proto), encoded and decoded by protoc."""
import json
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

PROTO = os.environ.get("SPARKPLUG_PROTO", os.path.join(os.path.dirname(__file__), "..", "..", "third_party", "tahu", "sparkplug_b", "sparkplug_b.proto"))
MSG = "org.eclipse.tahu.protobuf.Payload"
TS = 1767225600000


def encode(text):
    d = os.path.dirname(PROTO)
    return subprocess.run(["protoc", f"--proto_path={d}", f"--encode={MSG}", PROTO], input=text.encode(), capture_output=True, check=True).stdout


def decode(raw):
    d = os.path.dirname(PROTO)
    return subprocess.run(["protoc", f"--proto_path={d}", f"--decode={MSG}", PROTO], input=raw, capture_output=True, check=True).stdout.decode()


ndeath = encode(f"timestamp: {TS}\nmetrics {{ name: 'bdSeq' timestamp: {TS} datatype: 8 long_value: 3 }}")
nbirth = encode(f"""timestamp: {TS} seq: 0
metrics {{ name: 'bdSeq' timestamp: {TS} datatype: 8 long_value: 3 }}
metrics {{ name: 'Node Control/Rebirth' timestamp: {TS} datatype: 11 boolean_value: false }}
metrics {{ name: 'Temperature' timestamp: {TS} datatype: 10 double_value: 21.5 }}
metrics {{ name: 'Humidity' timestamp: {TS} datatype: 5 int_value: 40 }}""")
ndata = encode(f"timestamp: {TS + 10000} seq: 1\nmetrics {{ name: 'Temperature' timestamp: {TS + 10000} datatype: 10 double_value: 21.6 }}")
as_json = json.dumps({"timestamp": TS + 10000, "seq": 1, "metrics": [{"name": "Temperature", "timestamp": TS + 10000, "dataType": "Double", "value": 21.6}]}, separators=(",", ":")).encode()

print("topic namespace: spBv1.0/<group_id>/<message_type>/<edge_node_id>[/<device_id>]")
print(f"will topic for the node: spBv1.0/Plant1/NDEATH/node1, payload {len(ndeath)} bytes: {ndeath.hex(' ')}")
print(f"NBIRTH payload: {len(nbirth)} bytes with 4 metrics; NDATA with one metric: {len(ndata)} bytes (the same in JSON: {len(as_json)} bytes)")

with m.Broker() as b:
    ob = m.RawClient(b.port)
    ob.send(m.connect("scada", 60, True))
    ob.recv_packet()
    ob.send(m.subscribe(1, [("spBv1.0/#", 1)]))
    ob.recv_packet()
    node = m.RawClient(b.port)
    node.send(m.connect("node1", 60, True, will=("spBv1.0/Plant1/NDEATH/node1", ndeath, 1, False)))
    node.recv_packet()
    node.send(m.publish("spBv1.0/Plant1/NBIRTH/node1", nbirth, qos=0))
    node.send(m.publish("spBv1.0/Plant1/NDATA/node1", ndata, qos=0))
    time.sleep(0.3)
    print("\nthe SCADA side subscribes to spBv1.0/# and sees:")
    seen = []
    while True:
        p = ob.recv_packet(0.5)
        if not p:
            break
        seen.append(p)
        print("  " + m.describe(p).split(" payload=")[0].replace("PUBLISH flags=0000 ", ""))
    node.sock.close()          # the node dies: no DISCONNECT
    p = ob.recv_packet(2)
    print("  after the node's socket is closed without a DISCONNECT: " + m.describe(p).split(" payload=")[0].replace("PUBLISH flags=0000 ", ""))
    _, i = m.read_varint(p, 1)
    tl = int.from_bytes(p[i:i + 2], "big")
    body = p[i + 2 + tl + 2:]
    print("\ndecoded NDEATH payload (protoc --decode):")
    print("  " + decode(body).strip().replace("\n", "\n  "))
    print("\ndecoded NBIRTH payload:")
    print("  " + decode(nbirth).strip().replace("\n", "\n  "))
