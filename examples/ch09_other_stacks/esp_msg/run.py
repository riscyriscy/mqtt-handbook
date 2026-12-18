"""Chapter 9: the packet builder of ESP-MQTT, compiled on a host, against Paho MQTTPacket and a real broker."""
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "tools"))
import mqttlab as m  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ESP = os.environ.get("ESP_MQTT", os.path.join(HERE, "..", "..", "..", "third_party", "esp-mqtt"))
exe = os.path.join(HERE, "esp_msg")
subprocess.run(["cc", "-Wall", "-O1", "-I" + HERE + "/stubs", f"-I{ESP}/lib/mqtt_msg/include", f"-I{ESP}/include", f"-I{ESP}/lib/include",
                os.path.join(HERE, "esp_msg.c"), f"{ESP}/lib/mqtt_msg/mqtt_msg.c", "-o", exe], check=True)
out = subprocess.run([exe], capture_output=True, text=True, check=True).stdout.strip().splitlines()
packets = {}
for l in out:
    name, hexs = l.split(":", 1)
    packets[name] = bytes.fromhex(hexs.replace(" ", ""))
    print(f"{name}: {len(packets[name])} bytes: {hexs.strip()}")

print("\n== The same packets built by mqttlab, which follows the specification")
mine = {
    "CONNECT d1 keepalive 60 clean": m.connect("d1", 60, True),
    "CONNECT with will, persistent": m.connect("d1", 60, False, will=("dev/d1/status", b"offline", 1, True)),
    "PUBLISH QoS 0 t/a 21.5": m.publish("t/a", b"21.5"),
    "PUBLISH QoS 1 retain t/a 21.5 id 7": m.publish("t/a", b"21.5", qos=1, retain=True, pid=7),
    "SUBSCRIBE dev/d1/cmd QoS 1 id 1": m.subscribe(1, [("dev/d1/cmd", 1)]),
    "PUBACK id 7": m.ack(4, 7),
    "PINGREQ": m.pingreq(),
    "DISCONNECT": m.disconnect(),
}
for k, v in mine.items():
    print(f"{k}: {'identical' if v == packets[k] else 'DIFFERENT: ' + v.hex(' ') + ' vs ' + packets[k].hex(' ')}")

print("\n== The ESP-MQTT packets sent to a real broker")
with m.Broker() as b:
    c = m.RawClient(b.port)
    c.send(packets["CONNECT with will, persistent"])
    print("  " + m.describe(c.recv_packet()))
    c.send(packets["SUBSCRIBE dev/d1/cmd QoS 1 id 1"])
    print("  " + m.describe(c.recv_packet()))
    c.send(m.publish("dev/d1/cmd", b"hello", qos=1, pid=3))
    print("  " + m.describe(c.recv_packet()))
    r = c.recv_packet()
    print("  " + m.describe(r))
    c.send(packets["PUBACK id 7"].replace(b"\x00\x07", b"\x00\x01"))
    c.send(packets["PINGREQ"])
    print("  " + m.describe(c.recv_packet()))
    c.send(packets["DISCONNECT"])
    c.close()
os.remove(exe)
