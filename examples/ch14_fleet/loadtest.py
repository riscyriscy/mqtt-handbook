"""Chapter 14: memory and CPU of one Mosquitto broker as the number of connected devices grows. The devices are raw
asyncio clients, each with a subscription to its own command topic; the load is one QoS 0 publish per device per second."""
import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402


def rss_mb(pid):
    for l in open(f"/proc/{pid}/status"):
        if l.startswith("VmRSS"):
            return int(l.split()[1]) / 1024


def cpu_s(pid):
    f = open(f"/proc/{pid}/stat").read().split(")")[1].split()
    return (int(f[11]) + int(f[12])) / os.sysconf("SC_CLK_TCK")


async def device(i, port, ready, pub_evt, stop, counts):
    r, w = await asyncio.open_connection("127.0.0.1", port)
    w.write(m.connect(f"dev-{i:05d}", 600, True))
    await r.readexactly(4)
    w.write(m.subscribe(1, [(f"cmd/dev-{i:05d}", 0)]))
    await r.readexactly(5)
    ready.append(1)
    topic = f"dev/dev-{i:05d}/t"
    payload = b'{"t":21.5,"h":40}'
    await asyncio.sleep(i % 1000 / 1000)             # spread the devices over the second
    while not stop.is_set():
        if pub_evt.is_set():
            w.write(m.publish(topic, payload))
            counts[0] += 1
            await w.drain()
        await asyncio.sleep(1.0)
    w.close()


async def ingest(port, got):
    """One subscriber on dev/+/t, as an ingest service would be: counts the bytes it receives."""
    r, w = await asyncio.open_connection("127.0.0.1", port)
    w.write(m.connect("ingest", 600, True))
    await r.readexactly(4)
    w.write(m.subscribe(1, [("dev/+/t", 0)]))
    await r.readexactly(5)
    while True:
        data = await r.read(1 << 20)
        if not data:
            return
        got[0] += len(data)


async def main(sizes):
    b = m.Broker(extra="max_connections -1\nsys_interval 1").start()
    pid = b.proc.pid
    print(f"{'devices':>8} {'broker RSS MB':>14} {'KB per device':>14}")
    print(f"{0:>8} {rss_mb(pid):>14.1f} {'':>14}")
    base = rss_mb(pid)
    ready, counts = [], [0]
    pub_evt, stop = asyncio.Event(), asyncio.Event()
    tasks = []
    n = 0
    for target in sizes:
        while n < target:
            tasks.append(asyncio.create_task(device(n, b.port, ready, pub_evt, stop, counts)))
            n += 1
            if n % 500 == 0:
                await asyncio.sleep(0.2)
        while len(ready) < target:
            await asyncio.sleep(0.1)
        await asyncio.sleep(0.5)
        r = rss_mb(pid)
        print(f"{target:>8} {r:>14.1f} {(r - base) * 1024 / target:>14.1f}")
    got = [0]
    tasks.append(asyncio.create_task(ingest(b.port, got)))
    await asyncio.sleep(0.5)
    pub_evt.set()
    await asyncio.sleep(3)
    g0 = got[0]
    c0, t0, n0 = cpu_s(pid), time.time(), counts[0]
    await asyncio.sleep(10)
    c1, t1, n1 = cpu_s(pid), time.time(), counts[0]
    rate = (n1 - n0) / (t1 - t0)
    delivered = (got[0] - g0) / 36 / (t1 - t0)
    print(f"\nwith {sizes[-1]} devices each publishing once a second: {rate:.0f} publishes per second received by the broker, {delivered:.0f} per second delivered to one subscriber on dev/+/t")
    print(f"broker CPU: {(c1 - c0) / (t1 - t0) * 100:.0f} percent of one core, {(c1 - c0) / (n1 - n0) * 1e6:.0f} microseconds of CPU per publish")
    stop.set()
    pub_evt.clear()
    await asyncio.sleep(1.5)
    b.close()


asyncio.run(main([1000, 2500, 5000, 10000]))
