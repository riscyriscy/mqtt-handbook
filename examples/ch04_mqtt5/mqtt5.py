"""Chapter 4: MQTT 5 features, each shown by packets a real Mosquitto broker sent."""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

V = 5


def open_client(port, cid, clean=True, ka=60, props=b"", will=None):
    c = m.RawClient(port)
    c.send(m.connect(cid, ka, clean, version=V, props=props, will=will))
    return c, c.recv_packet()


def drain(c, tag, wait=0.4):
    n = 0
    while True:
        p = c.recv_packet(wait)
        if not p:
            return n
        print(f"  {tag}: {m.describe(p, V)}")
        n += 1


def sub(c, pid, flt, opts=1, props=b""):
    c.send(m.subscribe(pid, [(flt, opts)], V, props))
    return c.recv_packet()


def section(t):
    print(f"\n== {t}")


def pid_of(pkt):
    _, i = m.read_varint(pkt, 1)
    tl = int.from_bytes(pkt[i:i + 2], "big")
    return int.from_bytes(pkt[i + 2 + tl:i + 4 + tl], "big")


with m.Broker() as b:
    section("CONNACK: what the broker says about itself")
    c, ca = open_client(b.port, "")
    print("  " + m.describe(ca, V))
    c.close()

    section("Reason codes on acknowledgements")
    c, _ = open_client(b.port, "r1")
    c.send(m.publish("t/none", b"x", qos=1, pid=1, version=V))
    print("  publish QoS 1, nobody subscribed: " + m.describe(c.recv_packet(), V))
    c.send(m.disconnect(V, 0))
    c.close()


b = m.Broker(extra="acl_file {dir}/acl")
b.write("acl", "topic readwrite public/#\n")
with b.start():
    c, _ = open_client(b.port, "r2")
    print("  subscribe to secret/# (the ACL grants public/# only): " + m.describe(sub(c, 1, "secret/#"), V))
    print("  subscribe to public/#: " + m.describe(sub(c, 2, "public/#"), V))
    c.send(m.publish("secret/x", b"x", qos=1, pid=3, version=V))
    print("  publish QoS 1 to secret/x: " + m.describe(c.recv_packet(), V))
    c.close()
    c1, _ = open_client(b.port, "same")
    c2, _ = open_client(b.port, "same")
    print("  first 'same' after the second connects: " + m.describe(c1.recv_packet(), V))
    c1.close(); c2.close()

with m.Broker() as b:
    section("Session Expiry Interval: a session that ends on its own")
    for wait in (1, 4):
        c, _ = open_client(b.port, f"se{wait}", clean=False, props=m.prop_u32(0x11, 3))
        sub(c, 1, "cmd/x")
        c.send(m.disconnect(V, 0))
        c.close()
        time.sleep(wait)
        c, ca = open_client(b.port, f"se{wait}", clean=False, props=m.prop_u32(0x11, 3))
        print(f"  session expiry 3 s, back after {wait} s: session_present={ca[2] & 1}")
        c.close()
    c, _ = open_client(b.port, "se-zero", clean=False)
    c.send(m.disconnect(V, 0)); c.close()
    c, ca = open_client(b.port, "se-zero", clean=False)
    print(f"  no Session Expiry Interval at all (default 0), back at once: session_present={ca[2] & 1}")
    c.close()

    section("Message Expiry Interval: a command that must not run late")
    s, _ = open_client(b.port, "me-s", clean=False, props=m.prop_u32(0x11, 60))
    sub(s, 1, "cmd/me")
    s.send(m.disconnect(V, 0)); s.close()
    p, _ = open_client(b.port, "me-p")
    p.send(m.publish("cmd/me", b"short", 1, pid=1, version=V, props=m.prop_u32(0x02, 2)))
    p.recv_packet()
    p.send(m.publish("cmd/me", b"long", 1, pid=2, version=V, props=m.prop_u32(0x02, 60)))
    p.recv_packet()
    p.close()
    time.sleep(3)
    s, ca = open_client(b.port, "me-s", clean=False, props=m.prop_u32(0x11, 60))
    print("  reconnect after 3 s: " + m.describe(ca, V))
    drain(s, "gets")
    s.close()

    section("Receive Maximum: the client limits what the broker keeps in flight")
    s, _ = open_client(b.port, "rm-s", props=m.prop_u16(0x21, 3))
    sub(s, 1, "rm/#")
    p, _ = open_client(b.port, "rm-p")
    for i in range(8):
        p.send(m.publish(f"rm/{i}", b"x", 1, pid=i + 1, version=V))
    time.sleep(0.5)
    print(f"  Receive Maximum 3, 8 QoS 1 messages published: {drain(s, 'gets')} PUBLISH packets before any PUBACK")
    s.close(); p.close()

    section("Maximum Packet Size: the broker will not send what the client cannot hold")
    s, _ = open_client(b.port, "mp-s", props=m.prop_u32(0x27, 60))
    sub(s, 1, "mp/#")
    p, _ = open_client(b.port, "mp-p")
    p.send(m.publish("mp/small", b"x" * 10, version=V))
    p.send(m.publish("mp/large", b"x" * 100, version=V))
    print(f"  Maximum Packet Size 60, one 10 byte and one 100 byte payload published: {drain(s, 'gets')} PUBLISH packet(s) received")
    s.close(); p.close()

    section("Topic Alias: the topic name sent once")
    s, _ = open_client(b.port, "ta-s")
    sub(s, 1, "plant/line1/oven/temperature")
    p, ca = open_client(b.port, "ta-p")
    print("  broker's Topic Alias Maximum: " + [x for x in m.describe(ca, V).split("props=")[1].strip("[]").split("; ") if "Topic Alias" in x][0])
    first = m.publish("plant/line1/oven/temperature", b"21.5", version=V, props=m.prop_u16(0x23, 1))
    again = m.publish("", b"21.6", version=V, props=m.prop_u16(0x23, 1))
    plain = m.publish("plant/line1/oven/temperature", b"21.7", version=V)
    p.send(first); p.send(again)
    print(f"  with the alias: first PUBLISH {len(first)} bytes, later ones {len(again)} bytes; without an alias: {len(plain)} bytes")
    drain(s, "subscriber gets")
    s.close(); p.close()

    section("Response Topic and Correlation Data: carried through unchanged")
    s, _ = open_client(b.port, "rr-s")
    sub(s, 1, "cmd/d1/#")
    p, _ = open_client(b.port, "rr-p")
    pr = m.prop_str(0x08, "resp/ctrl1") + m.prop_str(0x09, b"\x00\x2a") + m.prop_str(0x03, "application/cbor") \
        + m.prop_u8(0x01, 0) + m.prop_pair("fw", "1.4")
    p.send(m.publish("cmd/d1/reboot", b"\x01", version=V, props=pr))
    drain(s, "subscriber gets")
    s.close(); p.close()

    section("Shared subscription: one group, several workers")
    ws = []
    for i in range(3):
        w, _ = open_client(b.port, f"w{i}")
        sub(w, 1, "$share/ingest/dev/+/data")
        ws.append(w)
    p, _ = open_client(b.port, "sh-p")
    for i in range(9):
        p.send(m.publish(f"dev/d{i}/data", str(i).encode(), version=V))
    time.sleep(0.4)
    counts = []
    for i, w in enumerate(ws):
        n = 0
        while w.recv_packet(0.2):
            n += 1
        counts.append(n)
    print("  9 messages, 3 members of the group: messages per member " + ", ".join(map(str, counts)))
    for w in ws:
        w.close()
    p.close()

    section("Subscription options: No Local and Retain Handling")
    c, _ = open_client(b.port, "nl")
    c.send(m.subscribe(1, [("echo/#", 0x04)], V))
    c.recv_packet()
    c.send(m.publish("echo/a", b"mine", version=V))
    print(f"  No Local set, publishing to my own subscription: {drain(c, 'gets')} PUBLISH packets back")
    c.close()
    r, _ = open_client(b.port, "rh-p")
    r.send(m.publish("ret/a", b"kept", version=V, retain=True))
    r.close()
    for name, opt in (("send retained (0)", 0x00), ("send only on a new subscription (1)", 0x10), ("never send (2)", 0x20)):
        c, _ = open_client(b.port, "rh")
        c.send(m.subscribe(1, [("ret/#", opt)], V)); c.recv_packet()
        got = 0
        while c.recv_packet(0.3):
            got += 1
        print(f"  Retain Handling {name}, first subscribe: {got} retained message(s)")
        c.send(m.subscribe(2, [("ret/#", opt)], V)); c.recv_packet()
        got = 0
        while c.recv_packet(0.3):
            got += 1
        print(f"  Retain Handling {name}, subscribing again: {got} retained message(s)")
        c.close()

    section("Will Delay Interval: a will that waits for the client to come back")
    w, _ = open_client(b.port, "wd", props=m.prop_u32(0x11, 30), will=("dev/wd/status", b"offline", 0, False, m.prop_u32(0x18, 3)))
    o, _ = open_client(b.port, "wd-o")
    sub(o, 1, "dev/wd/status")
    t0 = time.time()
    w.close()
    p = o.recv_packet(1.5)
    print(f"  will delay 3 s, connection lost at 0 s: {'will after %.1f s' % (time.time() - t0) if p else 'no will within 1.5 s'}")
    w, ca = open_client(b.port, "wd", clean=False, props=m.prop_u32(0x11, 30),
                        will=("dev/wd/status", b"offline", 0, False, m.prop_u32(0x18, 3)))
    back = time.time() - t0
    p = o.recv_packet(4)
    print(f"  client reconnected at {back:.1f} s, inside the delay: {'will arrived' if p else 'no will arrived in the next 4 s'}")
    t0 = time.time()
    w.close()
    p = o.recv_packet(6)
    print(f"  client then lost again, will delay 3 s: {'will after %.1f s' % (time.time() - t0) if p else 'no will'}")
    o.close()
