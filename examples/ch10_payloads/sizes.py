"""Chapter 10: the same reading in five encodings, and what each costs on the wire."""
import json
import os
import struct
import subprocess
import sys
import tempfile

import cbor2

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

reading = {"id": "d1", "ts": 1767225600, "t": 21.5, "h": 40, "bat": 3.71}

PROTO = '''syntax = "proto3";
message Reading { string id = 1; uint32 ts = 2; sint32 t_centi = 3; uint32 h = 4; uint32 bat_mv = 5; }
'''
text = 'id: "d1" ts: 1767225600 t_centi: 2150 h: 40 bat_mv: 3710'

with tempfile.TemporaryDirectory() as d:
    open(f"{d}/r.proto", "w").write(PROTO)
    pb = subprocess.run(["protoc", f"--proto_path={d}", "--encode=Reading", f"{d}/r.proto"], input=text.encode(), capture_output=True, check=True).stdout
    back = subprocess.run(["protoc", f"--proto_path={d}", "--decode=Reading", f"{d}/r.proto"], input=pb, capture_output=True, check=True).stdout.decode().split()

js_pretty = json.dumps(reading, indent=2).encode()
js = json.dumps(reading, separators=(",", ":")).encode()
js_short = json.dumps({"i": "d1", "s": 1767225600, "t": 21.5, "h": 40, "b": 3.71}, separators=(",", ":")).encode()
cb = cbor2.dumps(reading)
cb_short = cbor2.dumps({"i": "d1", "s": 1767225600, "t": 21.5, "h": 40, "b": 3.71})
cb_array = cbor2.dumps(["d1", 1767225600, 2150, 40, 3710])
rec = struct.pack(">I h B H", 1767225600, 2150, 40, 3710)

rows = [("JSON with indentation", js_pretty), ("JSON, compact", js), ("JSON, one-letter keys", js_short), ("CBOR, full keys", cb),
        ("CBOR, one-letter keys", cb_short), ("CBOR, an array", cb_array), ("Protocol Buffers (protoc 3.21)", pb),
        ("Fixed record, big endian, 9 bytes", rec)]
print(f"{'encoding':<34} {'payload':>8} {'PUBLISH':>8}  (topic 'dev/d1/telemetry', QoS 0, MQTT 3.1.1)")
for name, data in rows:
    print(f"{name:<34} {len(data):>8} {len(m.publish('dev/d1/telemetry', data)):>8}")
print()
print("protoc --decode of the Protocol Buffers bytes:", " ".join(back))
print("Protocol Buffers bytes:", pb.hex(" "))
print("CBOR array bytes:      ", cb_array.hex(" "))
print("fixed record bytes:    ", rec.hex(" "))

print("\nThe cost of the topic name, for a 9 byte payload at QoS 0")
for t in ("a/1", "dev/d1/t", "dev/d1/telemetry", "sites/plant-4/line-2/oven-7/zone-3/temperature/celsius"):
    print(f"  {t:<58} topic {len(t):>3} bytes, PUBLISH {len(m.publish(t, rec)):>3} bytes")
