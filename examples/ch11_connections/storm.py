"""Chapter 11: a reconnect storm. N raw MQTT clients are connected to a broker; the broker is killed and restarted;
each client reconnects by a fixed delay or by exponential backoff with full jitter. Counts attempts per half second."""
import asyncio
import os
import random
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 1500
DOWN_S = 2.0          # the broker is away for this long
BUCKET = 0.5


async def client(i, port, policy, log, state):
    attempt = 0
    while True:
        t_try = time.time()
        try:
            r, w = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", port), 5)
            w.write(m.connect(f"dev-{i:05d}", 60, True))
            await w.drain()
            hdr = await asyncio.wait_for(r.readexactly(4), 10)
            assert hdr[0] >> 4 == 2
            log.append((t_try, time.time(), True))
            state["up"] += 1
            attempt = 0
            await r.read(1)                       # blocks until the broker goes away
            state["up"] -= 1
            w.close()
        except (OSError, asyncio.TimeoutError, asyncio.IncompleteReadError):
            log.append((t_try, time.time(), False))
        if policy == "fixed":
            delay = 1.0
        else:
            delay = random.uniform(0, min(30.0, 1.0 * 2 ** attempt))
        attempt += 1
        await asyncio.sleep(delay)


async def run(policy):
    b = m.Broker(extra="max_connections -1").start()
    state = {"up": 0}
    log = []
    tasks = [asyncio.create_task(client(i, b.port, policy, log, state)) for i in range(N)]
    t_start = time.time()
    while state["up"] < N and time.time() - t_start < 60:
        await asyncio.sleep(0.1)
    initial = time.time() - t_start
    log.clear()
    b.kill9()
    t0 = time.time()
    await asyncio.sleep(DOWN_S)
    b.start()
    t_restart = time.time() - t0
    while state["up"] < N and time.time() - t0 < 120:
        await asyncio.sleep(0.1)
    t_all = time.time() - t0
    await asyncio.sleep(1.0)
    ok = [l for l in log if l[2]]
    bad = [l for l in log if not l[2]]
    buckets, good_b = {}, {}
    for t_try, _, good in log:
        k = int((t_try - t0) / BUCKET)
        buckets[k] = buckets.get(k, 0) + 1
        good_b[k] = good_b.get(k, 0) + (1 if good else 0)
    lat = sorted(end - t_try for t_try, end, good in log if good)
    peak_k = max(buckets, key=buckets.get)
    print(f"{policy:<26} clients {N}  first connect of all {initial:4.1f} s  broker back at {t_restart:3.1f} s  all {N} connected at {t_all:5.1f} s")
    print(f"{'':<26} attempts {len(log)} (failed {len(bad)}), busiest half second {peak_k * BUCKET:4.1f} s to {peak_k * BUCKET + BUCKET:4.1f} s: {buckets[peak_k]} attempts")
    print(f"{'':<26} CONNECT to CONNACK: median {lat[len(lat) // 2] * 1000:5.0f} ms, 99th percentile {lat[int(len(lat) * 0.99)] * 1000:6.0f} ms, worst {lat[-1] * 1000:6.0f} ms")
    line = " ".join(f"{k * BUCKET:.1f}s:{good_b.get(k, 0)}/{buckets[k] - good_b.get(k, 0)}" for k in sorted(buckets)[:14])
    print(f"{'':<26} attempts per half second, succeeded/failed: {line}")
    for t in tasks:
        t.cancel()
    b.close()


random.seed(7)
for policy in ("fixed", "exponential, full jitter"):
    asyncio.run(run("fixed" if policy == "fixed" else "backoff"))
