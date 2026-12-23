"""Chapter 14: what retained messages cost a broker. One retained status message per device, 38 byte topics and 100 byte payloads.
Part 1: the memory of the broker. Part 2: a new subscriber to the whole tree, with the default queue limits and without them.
Part 3: the time to restart a broker that saved its messages."""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
import mqttlab as m  # noqa: E402


def rss_mb(pid):
    for line in open(f"/proc/{pid}/status"):
        if line.startswith("VmRSS"):
            return int(line.split()[1]) / 1024
    return 0.0


def topic(i):
    return f"plant/line{i % 100:02d}/cell{i % 1000:03d}/dev{i:07d}/status"


PAYLOAD = b"x" * 100


def load(b, n):
    c = m.RawClient(b.port, timeout=30)
    c.send(m.connect("loader", 60, True))
    c.recv_packet()
    for lo in range(0, n, 5000):
        c.send(b"".join(m.publish(topic(i), PAYLOAD, retain=True) for i in range(lo, min(n, lo + 5000))))
    c.send(m.pingreq())
    while True:
        p = c.recv_packet(30)
        if p and p[0] == 0xD0:
            break
    c.close()


def subscribe_all(b, n):
    s = m.RawClient(b.port, timeout=30)
    s.send(m.connect("viewer", 60, True))
    s.recv_packet()
    t0 = time.monotonic()
    s.send(m.subscribe(1, [("plant/#", 0)]))
    got, last = 0, t0
    while got < n:
        p = s.recv_packet(3)
        if not p:
            break
        if p[0] >> 4 == 3:
            got += 1
            last = time.monotonic()
    s.close()
    return got, last - t0


print("memory of the broker")
print(f"{'retained':>9} {'RSS before MB':>14} {'RSS after MB':>13} {'bytes each':>11}")
for n in (10_000, 100_000, 500_000):
    with m.Broker() as b:
        before = rss_mb(b.proc.pid)
        load(b, n)
        after = rss_mb(b.proc.pid)
        print(f"{n:>9} {before:>14.1f} {after:>13.1f} {(after - before) * 1024 * 1024 / n:>11.0f}")

print("\na new subscriber to plant/# at QoS 0, 100000 retained messages")
n = 100_000
for label, extra in (("default queue limits", ""), ("queue_qos0_messages true, max_queued_messages 0", "queue_qos0_messages true\nmax_queued_messages 0")):
    with m.Broker(extra=extra) as b:
        load(b, n)
        got, secs = subscribe_all(b, n)
        print(f"  {label}: received {got} of {n}, the last after {secs:.2f} s")

print("\nrestart of a broker with persistence, 100000 retained messages")
b = m.Broker(persistence=True).start()
load(b, n)
t0 = time.monotonic()
b.stop()
stop_s = time.monotonic() - t0
db = os.path.getsize(os.path.join(b.dir, "mosquitto.db"))
t0 = time.monotonic()
b.start()
start_s = time.monotonic() - t0
print(f"  stop with SIGTERM: {stop_s:.2f} s, mosquitto.db {db / 1e6:.1f} MB; start until the port accepts: {start_s:.2f} s, RSS {rss_mb(b.proc.pid):.1f} MB")
got, secs = subscribe_all(b, n)
print(f"  after the restart a subscriber to plant/# received {got} of {n}")
b.close()
