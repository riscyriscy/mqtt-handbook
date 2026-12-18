"""Chapter 14: MQTT-SN over UDP through the gateway of the Eclipse Mosquitto RSMB broker, to an MQTT subscriber."""
import os
import socket
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

RSMB = os.environ.get("RSMB", os.path.join(os.path.dirname(__file__), "..", "..", "third_party", "mosquitto.rsmb", "rsmb", "src", "broker_mqtts"))
NAMES = {0x04: "CONNECT", 0x05: "CONNACK", 0x0A: "REGISTER", 0x0B: "REGACK", 0x0C: "PUBLISH", 0x0D: "PUBACK", 0x16: "PINGREQ",
         0x17: "PINGRESP", 0x18: "DISCONNECT", 0x12: "SUBSCRIBE", 0x13: "SUBACK"}


def sn(msgtype, body=b""):
    n = 2 + len(body)
    return bytes([n, msgtype]) + body


def show(tag, pkt):
    print(f"  {tag}: {NAMES.get(pkt[1], hex(pkt[1]))}, {len(pkt)} bytes: {pkt.hex(' ')}")


port_mqtt, port_sn = m.free_port(), m.free_port()
cfg = tempfile.mktemp(suffix=".conf")
open(cfg, "w").write(f"listener {port_mqtt} INADDR_ANY\nlistener {port_sn} INADDR_ANY mqtts\n")
proc = subprocess.Popen([RSMB, cfg], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=tempfile.gettempdir())
for _ in range(100):
    try:
        socket.create_connection(("127.0.0.1", port_mqtt), timeout=0.2).close()
        break
    except OSError:
        time.sleep(0.05)

sub = m.RawClient(port_mqtt)
sub.send(m.connect("station", 60, True))
sub.recv_packet()
sub.send(m.subscribe(1, [("dev/d1/#", 0)]))
sub.recv_packet()

u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
u.settimeout(2)
gw = ("127.0.0.1", port_sn)


def exchange(pkt, tag, expect=True):
    u.sendto(pkt, gw)
    show(tag + " sent", pkt)
    if expect:
        r, _ = u.recvfrom(1024)
        show(tag + " reply", r)
        return r


print("== An MQTT-SN client with no TCP and no topic names on the wire")
exchange(sn(0x04, bytes([0x04, 0x01, 0x00, 0x3C]) + b"sn1"), "CONNECT")
r = exchange(sn(0x0A, b"\x00\x00\x00\x01" + b"dev/d1/temp"), "REGISTER dev/d1/temp")
tid = r[2:4]
print(f"  the gateway assigned topic id {int.from_bytes(tid, 'big')} to the 11 byte name")
pub = sn(0x0C, b"\x00" + tid + b"\x00\x00" + b"21.5")
exchange(pub, "PUBLISH QoS 0", expect=False)
p = sub.recv_packet(2)
print("  the MQTT subscriber received: " + m.describe(p))
mqtt_pub = m.publish("dev/d1/temp", b"21.5")
print(f"  the same reading as an MQTT 3.1.1 PUBLISH is {len(mqtt_pub)} bytes against {len(pub)} bytes in MQTT-SN; "
      f"in the IP packet that is {len(mqtt_pub) + 52} bytes over TCP (with timestamps) against {len(pub) + 28} bytes over UDP")

print("\n== A short topic name of two characters needs no REGISTER")
short = sn(0x0C, bytes([0x02]) + b"t1" + b"\x00\x00" + b"19.0")
exchange(short, "PUBLISH to short topic t1, nobody subscribes yet", expect=False)
sub.send(m.subscribe(2, [("t1", 0)]))
sub.recv_packet()
exchange(short, "PUBLISH to short topic t1 again, now that an MQTT client subscribes to t1", expect=False)
print("  the MQTT subscriber received: " + m.describe(sub.recv_packet(2)))

proc.terminate()
sub.close()
u.close()
