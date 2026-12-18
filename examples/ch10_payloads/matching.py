"""Chapter 10: which topics a filter matches, decided by a real Mosquitto broker."""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

CASES = [
    ("dev/+/temp", "dev/d1/temp"), ("dev/+/temp", "dev/d1/x/temp"), ("dev/+/temp", "dev//temp"), ("dev/#", "dev"),
    ("dev/#", "dev/d1/temp"), ("dev/#", "dev/"), ("#", "dev/d1/temp"), ("#", "$SYS/broker/uptime"), ("+/broker/uptime", "$SYS/broker/uptime"),
    ("$SYS/#", "$SYS/broker/uptime"), ("dev/d1", "Dev/d1"), ("/dev/d1", "dev/d1"), ("dev/d1/", "dev/d1"), ("dev/d1+", "dev/d12"),
]

with m.Broker(extra="sys_interval 1") as b:
    print(f"{'filter':<20} {'topic':<22} delivered")
    for flt, topic in CASES:
        s = m.RawClient(b.port)
        s.send(m.connect("s", 60, True))
        s.recv_packet()
        s.send(m.subscribe(1, [(flt, 0)]))
        ack = s.recv_packet()
        if not ack:
            print(f"{flt:<20} {topic:<22} the broker closed the connection at the SUBSCRIBE (invalid filter)")
            s.close()
            continue
        if topic.startswith("$SYS"):
            got = s.recv_packet(1.6)
            print(f"{flt:<20} {topic:<22} {'yes' if got else 'no'} (waited 1.6 s for the broker's own $SYS publish)")
        else:
            p = m.RawClient(b.port)
            p.send(m.connect("p", 60, True))
            p.recv_packet()
            p.send(m.publish(topic, b"x"))
            got = s.recv_packet(0.3)
            print(f"{flt:<20} {topic:<22} {'yes' if got else 'no'}")
            p.close()
        s.close()
    print()
    print("A PUBLISH whose topic contains a wildcard, with a subscriber on #:")
    s = m.RawClient(b.port)
    s.send(m.connect("s2", 60, True))
    s.recv_packet()
    s.send(m.subscribe(1, [("#", 0)]))
    s.recv_packet()
    for topic in ("dev/d1/temp", "dev/+/temp", "dev/#"):
        p = m.RawClient(b.port)
        p.send(m.connect("p", 60, True))
        p.recv_packet()
        p.send(m.publish(topic, b"x"))
        got = s.recv_packet(0.4)
        p.send(b"\xc0\x00")
        alive = p.recv_packet(0.5) is not None
        print(f"  {topic:<14} delivered: {'yes' if got else 'no':<4} the publisher's connection: {'open' if alive else 'closed by the broker'}")
        p.close()
