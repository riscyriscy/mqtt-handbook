"""Chapter 5: a WebSocket listener. A client opens it with an HTTP upgrade and then sends MQTT packets inside WebSocket frames."""
import base64
import os
import socket
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402


def frame(payload: bytes) -> bytes:
    """A masked binary WebSocket frame, as a client must send it (payloads up to 125 bytes)."""
    mask = os.urandom(4)
    return bytes([0x82, 0x80 | len(payload)]) + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(payload))


def unframe(data: bytes) -> bytes:
    """The payload of one unmasked frame from the broker."""
    return data[2:2 + (data[1] & 0x7F)]


port = m.free_port()
with m.Broker(extra=f"listener {port} 127.0.0.1\nprotocol websockets\n") as b:
    s = socket.create_connection(("127.0.0.1", port))
    key = base64.b64encode(os.urandom(16)).decode()
    s.sendall((f"GET /mqtt HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Protocol: mqtt\r\n\r\n").encode())
    time.sleep(0.3)
    reply = s.recv(2000).decode().split("\r\n")
    print("the upgrade request asks for the sub-protocol mqtt; the broker answers:")
    for line in reply:
        if line and not line.startswith("Sec-WebSocket-Accept"):
            print("  " + line)
    for name, pkt in (("CONNECT", m.connect("web1", 60)), ("PINGREQ", m.pingreq())):
        wire = frame(pkt)
        s.sendall(wire)
        time.sleep(0.3)
        back = s.recv(100)
        inner = unframe(back)
        print(f"sent {name}: {len(pkt)} bytes of MQTT in {len(wire)} bytes of frame")
        print(f"  got {m.describe(inner).split()[0]}: {len(inner)} bytes of MQTT in {len(back)} bytes of frame")
    s.close()
