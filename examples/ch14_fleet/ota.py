"""Chapter 14: a firmware image in MQTT messages. A publisher sends a 256 KiB image in chunks at QoS 1 to a device that subscribed to
the chunk topic, with 1 or 10 chunks in flight; the device checks the SHA-256 of what it received. The bytes are MQTT bytes on one hop, the PUBLISH packets with their PUBACKs."""
import hashlib
import os
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
import mqttlab as m  # noqa: E402

IMAGE = bytes(i * 7 % 251 for i in range(256 * 1024))


def run(chunk, window):
    chunks = [IMAGE[i:i + chunk] for i in range(0, len(IMAGE), chunk)]
    with m.Broker() as b:
        dev = m.RawClient(b.port, timeout=30)
        dev.send(m.connect("d1", 60, True))
        dev.recv_packet()
        dev.send(m.subscribe(1, [("dev/d1/ota/#", 1)]))
        dev.recv_packet()
        got = {}

        def device():
            while len(got) < len(chunks):
                p = dev.recv_packet(10)
                if not p:
                    return
                if p[0] >> 4 != 3:
                    continue
                _, i = m.read_varint(p, 1)
                tl = int.from_bytes(p[i:i + 2], "big")
                topic = p[i + 2:i + 2 + tl].decode()
                pid = int.from_bytes(p[i + 2 + tl:i + 4 + tl], "big")
                got[int(topic.rsplit("/", 1)[1])] = p[i + 4 + tl:]
                dev.send(m.ack(4, pid))

        th = threading.Thread(target=device)
        th.start()
        pub = m.RawClient(b.port, timeout=30)
        pub.send(m.connect("server", 60, True))
        pub.recv_packet()
        inflight, sent, overhead, acklen = 0, 0, 0, 0
        while sent < len(chunks) or inflight:
            while sent < len(chunks) and inflight < window:
                pk = m.publish(f"dev/d1/ota/{sent}", chunks[sent], qos=1, pid=sent % 60000 + 1)
                overhead = len(pk) - len(chunks[sent])
                pub.send(pk)
                sent += 1
                inflight += 1
            p = pub.recv_packet(10)
            if p and p[0] >> 4 == 4:
                inflight -= 1
                acklen = len(p)
        th.join()
        data = b"".join(got[i] for i in sorted(got))
        ok = hashlib.sha256(data).digest() == hashlib.sha256(IMAGE).digest()
        return len(chunks), overhead, acklen, ok


print(f"{'chunk bytes':>11} {'in flight':>10} {'chunks':>7} {'PUBLISH adds':>13} {'PUBACK':>7} {'bytes on one hop':>18} {'overhead':>9} {'SHA-256 matches':>16}")
for chunk in (256, 1024, 4096):
    for window in (1, 10):
        n, ov, ack, ok = run(chunk, window)
        total = len(IMAGE) + n * (ov + ack)
        print(f"{chunk:>11} {window:>10} {n:>7} {ov:>13} {ack:>7} {total:>18} {(total - len(IMAGE)) / len(IMAGE) * 100:>8.1f}% {str(ok):>16}")
