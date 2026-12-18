"""Chapter 3: how long after the last packet of a silent client Mosquitto publishes its will, for several keep-alive values.
The link is made half open by a proxy that stops forwarding, so the broker sees silence and no close."""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

print("keep-alive  will after   (3/2 of the keep-alive)")
for ka in (2, 3, 4, 5, 8, 10, 16):
    with m.Broker() as b:
        px = m.Proxy(b.port)
        w = m.RawClient(px.port)
        w.send(m.connect("w1", ka, True, will=("dev/d1/status", b"offline", 0, False)))
        w.recv_packet()
        s = m.RawClient(b.port)
        s.send(m.connect("watch", 60, True))
        s.recv_packet()
        s.send(m.subscribe(1, [("dev/+/status", 0)]))
        s.recv_packet()
        px.hold = True                       # from here the broker hears nothing more from w1
        t0 = time.monotonic()
        p = s.recv_packet(ka * 4.0)
        dt = time.monotonic() - t0
        print(f"{ka:>7} s  {dt:>7.1f} s   ({ka * 1.5:.1f} s)" if p else f"{ka:>7} s  no will within {ka * 4} s")
        px.close()
