"""Chapter 4, more version 5 features: subscription identifier, payload format and content type, a bad topic alias, and enhanced authentication without a plugin."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

V = 5


def client(port, cid, props=b""):
    c = m.RawClient(port)
    c.send(m.connect(cid, 60, True, version=V, props=props))
    return c, c.recv_packet()


def section(t):
    print(f"\n== {t}")


with m.Broker() as b:
    section("Subscription identifier, payload format and content type")
    s, _ = client(b.port, "sub")
    s.send(m.subscribe(1, [("dev/#", 1)], V, bytes([0x0B]) + m.varint(7)))
    print("  subscribe with Subscription Identifier 7: " + m.describe(s.recv_packet(), V).replace("flags=0000 len=4 ", ""))
    p, _ = client(b.port, "pub")
    props = m.prop_u8(0x01, 1) + m.prop_str(0x03, "application/json")
    pk = m.publish("dev/d1/telemetry", b'{"t":21.5}', version=V, props=props)
    p.send(pk)
    print(f"  publish of {len(pk)} bytes with Payload Format Indicator 1 and Content Type application/json")
    d = m.describe(s.recv_packet(), V)
    print("  the subscriber receives a PUBLISH on dev/d1/telemetry with the properties")
    print("    " + d.split(" props=[")[1].rstrip("]").replace("; ", "\n    "))
    s.close()
    p.close()

    section("A topic alias above the maximum, and an alias of 0")
    c, ca = client(b.port, "alias1")
    print("  CONNACK: " + m.describe(ca, V).replace("flags=0000 len=9 session_present=0 ", ""))
    c.send(m.publish("dev/d1/telemetry", b"x", version=V, props=m.prop_u16(0x23, 11)))
    print("  PUBLISH with Topic Alias 11, maximum 10: " + m.describe(c.recv_packet(), V).replace("flags=0000 len=1 ", ""))
    c, _ = client(b.port, "alias2")
    c.send(m.publish("dev/d1/telemetry", b"x", version=V, props=m.prop_u16(0x23, 0)))
    print("  PUBLISH with Topic Alias 0: " + m.describe(c.recv_packet(), V).replace("flags=0000 len=1 ", ""))

    section("Enhanced authentication on a broker without a plugin")
    c, ca = client(b.port, "auth1", m.prop_str(0x15, "SCRAM-SHA-256") + m.prop_str(0x16, "n,,n=d1,r=fyko"))
    print("  CONNECT with Authentication Method SCRAM-SHA-256: " + m.describe(ca, V).replace("flags=0000 len=3 session_present=0 ", "").replace(" props=[]", ""))
