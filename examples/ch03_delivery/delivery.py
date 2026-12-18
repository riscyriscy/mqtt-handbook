"""Chapter 3: delivery, sessions and failure, against a real Mosquitto broker. Every line is decoded from
packets that the broker sent."""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402


def say(c, tag):
    return lambda p: print(f"  {tag}: {m.describe(p)}")


def open_client(port, cid, clean=True, ka=60, will=None):
    c = m.RawClient(port)
    c.send(m.connect(cid, ka, clean, will=will))
    ack = c.recv_packet()
    return c, ack


def drain(c, tag, wait=0.4):
    n = 0
    while True:
        p = c.recv_packet(wait)
        if not p:
            return n
        print(f"  {tag}: {m.describe(p)}")
        n += 1


def pid_of(pkt):
    """The packet identifier of a PUBLISH with QoS above 0."""
    _, i = m.read_varint(pkt, 1)
    tl = int.from_bytes(pkt[i:i + 2], "big")
    return int.from_bytes(pkt[i + 2 + tl:i + 4 + tl], "big")


def section(t):
    print(f"\n== {t}")


# ------------------------------------------------------------------ QoS 1 and the DUP flag
section("QoS 1: a PUBLISH that is never acknowledged is sent again with DUP")
with m.Broker() as b:
    s, _ = open_client(b.port, "s1", clean=False)
    s.send(m.subscribe(1, [("t/#", 1)]))
    drain(s, "s1")
    p, _ = open_client(b.port, "p1")
    p.send(m.publish("t/a", b"21.5", qos=1, pid=7))
    drain(p, "p1")
    drain(s, "s1 gets")
    s.close()
    time.sleep(0.2)
    s, ack = open_client(b.port, "s1", clean=False)
    print(f"  s1 reconnects: {m.describe(ack)}")
    got = drain(s, "s1 gets")
    s.send(m.ack(4, 1))
    s.close()

# ------------------------------------------------------------------ QoS 2
section("QoS 2: four packets for each hop")
with m.Broker() as b:
    s, _ = open_client(b.port, "s2")
    s.send(m.subscribe(1, [("t/#", 2)]))
    drain(s, "s2")
    p, _ = open_client(b.port, "p2")
    p.send(m.publish("t/a", b"21.5", qos=2, pid=9))
    pr = p.recv_packet()
    print(f"  p2: {m.describe(pr)}")
    p.send(m.ack(6, 9))
    print(f"  p2: {m.describe(p.recv_packet())}")
    d = s.recv_packet()
    print(f"  s2 gets: {m.describe(d)}")
    pid = pid_of(d)
    s.send(m.ack(5, pid))
    print(f"  s2 gets: {m.describe(s.recv_packet())}")
    s.send(m.ack(7, pid))

# ------------------------------------------------------------------ the lower QoS wins
section("The delivered QoS is the lower of the two")
with m.Broker() as b:
    s, _ = open_client(b.port, "s3")
    s.send(m.subscribe(1, [("t/#", 0)]))
    print(f"  s3: {m.describe(s.recv_packet())}")
    p, _ = open_client(b.port, "p3")
    p.send(m.publish("t/a", b"x", qos=2, pid=1))
    drain(p, "p3")
    p.send(m.ack(6, 1))
    drain(p, "p3")
    drain(s, "s3 gets")

# ------------------------------------------------------------------ sessions
section("Persistent session: messages queue while the client is away")
for clean in (False, True):
    with m.Broker() as b:
        s, _ = open_client(b.port, "s4", clean=False)
        s.send(m.subscribe(1, [("cmd/d1", 1)]))
        s.recv_packet()
        s.send(m.disconnect())
        s.close()
        p, _ = open_client(b.port, "p4")
        for i in range(3):
            p.send(m.publish("cmd/d1", f"c{i}".encode(), qos=1, pid=i + 1))
            p.recv_packet()
        s, ack = open_client(b.port, "s4", clean=clean)
        print(f"  reconnect with clean_session={int(clean)}: {m.describe(ack)}")
        n = drain(s, "gets")
        print(f"  queued messages delivered: {n}")

section("The queue of a session is bounded: max_queued_messages 2")
with m.Broker(extra="max_queued_messages 2") as b:
    s, _ = open_client(b.port, "s5", clean=False)
    s.send(m.subscribe(1, [("cmd/d1", 1)]))
    s.recv_packet()
    s.send(m.disconnect())
    s.close()
    p, _ = open_client(b.port, "p5")
    for i in range(5):
        p.send(m.publish("cmd/d1", f"c{i}".encode(), qos=1, pid=i + 1))
        p.recv_packet()
    s, ack = open_client(b.port, "s5", clean=False)
    drain(s, "gets")
    for l in b.log():
        if "dropped" in l:
            print("  broker log: " + l)
            break

section("The in-flight window: max_inflight_messages")
for limit in (20, 5):
    with m.Broker(extra=f"max_inflight_messages {limit}") as b:
        s, _ = open_client(b.port, "s6")
        s.send(m.subscribe(1, [("t/#", 1)]))
        s.recv_packet()
        p, _ = open_client(b.port, "p6")
        for i in range(30):
            p.send(m.publish("t/a", b"x", qos=1, pid=i + 1))
        time.sleep(0.5)
        n = 0
        while s.recv_packet(0.3):
            n += 1
        print(f"  max_inflight_messages {limit}: the subscriber received {n} of 30 before it acknowledged any")

# ------------------------------------------------------------------ retained
section("Retained messages")
with m.Broker() as b:
    p, _ = open_client(b.port, "p7")
    p.send(m.publish("dev/d1/state", b"on", qos=0, retain=True))
    p.send(m.publish("dev/d2/state", b"off", qos=0, retain=True))
    time.sleep(0.2)
    s, _ = open_client(b.port, "s7")
    s.send(m.subscribe(1, [("dev/+/state", 0)]))
    drain(s, "new subscriber")
    p.send(m.publish("dev/d1/state", b"", qos=0, retain=True))
    time.sleep(0.2)
    s2, _ = open_client(b.port, "s7b")
    s2.send(m.subscribe(1, [("#", 0)]))
    drain(s2, "after clearing d1, subscribing to #")

# ------------------------------------------------------------------ will
section("Last will: when it is published")
for how in ("socket closed", "DISCONNECT sent", "silence (half-open link)"):
    with m.Broker() as b:
        w, _ = open_client(b.port, "w1", ka=2, will=("dev/d1/status", b"offline", 0, True)) if how != "silence (half-open link)" else (None, None)
        px = None
        if how == "silence (half-open link)":
            px = m.Proxy(b.port)
            w = m.RawClient(px.port)
            w.send(m.connect("w1", 2, True, will=("dev/d1/status", b"offline", 0, True)))
            w.recv_packet()
        s, _ = open_client(b.port, "watch")
        s.send(m.subscribe(1, [("dev/+/status", 0)]))
        s.recv_packet()
        t0 = time.monotonic()
        if how == "socket closed":
            w.close()
        elif how == "DISCONNECT sent":
            w.send(m.disconnect())
            w.close()
        else:
            px.hold = True
        p = s.recv_packet(6.0)
        dt = time.monotonic() - t0
        print(f"  {how}: " + (f"will received after {dt:.1f} s: {m.describe(p)}" if p else "no will within 6 s"))
        if px:
            px.close()
