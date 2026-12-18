"""Chapter 11: a device with no clock. Samples taken while the link was down are published late; each carries the
device's uptime at the sample and at the send, and the station rebuilds the sample time from its own receive time."""
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

boot = time.monotonic()


def uptime_ms():
    return int((time.monotonic() - boot) * 1000)


with m.Broker() as b:
    station = m.RawClient(b.port)
    station.send(m.connect("station", 60, True))
    station.recv_packet()
    station.send(m.subscribe(1, [("dev/d1/telemetry", 0)]))
    station.recv_packet()

    received = []

    def listen():
        while len(received) < 5:
            pkt = station.recv_packet(5)
            if not pkt:
                return
            received.append((time.time(), pkt))
    threading.Thread(target=listen, daemon=True).start()

    samples = []                       # (seq, uptime at the sample, true wall time of the sample)
    for seq in range(1, 6):            # five samples while the link is down, one per 0.4 s
        time.sleep(0.4)
        samples.append((seq, uptime_ms(), time.time()))
    time.sleep(1.0)                    # the link comes back a second after the last sample
    dev = m.RawClient(b.port)
    dev.send(m.connect("d1", 60, True))
    dev.recv_packet()
    for seq, up, _ in samples:
        body = json.dumps({"seq": seq, "up": up, "now": uptime_ms(), "t": 21.0 + seq / 10}, separators=(",", ":")).encode()
        dev.send(m.publish("dev/d1/telemetry", body))
        time.sleep(0.05)
    print(f"{'seq':>3} {'sample uptime':>14} {'sent at uptime':>15} {'age at receive':>15} {'rebuilt - true':>15}")
    time.sleep(0.5)
    for (seq, up, true_t), (t_recv, pkt) in zip(samples, received):
        _, i = m.read_varint(pkt, 1)
        tl = int.from_bytes(pkt[i:i + 2], "big")
        msg = json.loads(pkt[i + 2 + tl:])
        age_ms = msg["now"] - msg["up"]
        rebuilt = t_recv - age_ms / 1000
        print(f"{msg['seq']:>3} {msg['up']:>11} ms {msg['now']:>12} ms {age_ms:>12} ms {(rebuilt - true_t) * 1000:>12.1f} ms")
    station.close()
    dev.close()
