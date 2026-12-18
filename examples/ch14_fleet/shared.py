"""Chapter 14: a group of workers on a shared subscription. One worker is killed in the middle of the run with messages
in flight. QoS 1, MQTT 5, session expiry 0 on the workers (they are stateless)."""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

V = 5
N = 600


class Worker:
    def __init__(self, port, name, ack_delay=0.0):
        self.name, self.got, self.dups, self.ack_delay, self.alive = name, [], 0, ack_delay, True
        self.c = m.RawClient(port)
        self.c.send(m.connect(name, 60, True, version=V))
        self.c.recv_packet()
        self.c.send(m.subscribe(1, [("$share/ingest/dev/+/data", 1)], V))
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while self.alive:
            p = self.c.recv_packet(0.2)
            if not p or p[0] >> 4 != 3:
                continue
            _, i = m.read_varint(p, 1)
            tl = int.from_bytes(p[i:i + 2], "big")
            pid = int.from_bytes(p[i + 2 + tl:i + 4 + tl], "big")
            _, j = m.decode_props(p, i + 4 + tl)
            self.got.append(p[j:].decode())
            if p[0] & 0x08:
                self.dups += 1
            time.sleep(self.ack_delay)
            if self.alive:
                self.c.send(m.ack(4, pid, V))

    def kill(self):
        self.alive = False
        self.c.sock.close()


def trial(ack_delay):
    with m.Broker() as b:
        workers = [Worker(b.port, f"w{i}", ack_delay=ack_delay) for i in range(3)]
        time.sleep(0.3)
        p = m.RawClient(b.port)
        p.send(m.connect("fleet", 60, True, version=V))
        p.recv_packet()
        t0 = time.time()
        killed_at = 0.0
        for n in range(N):
            p.send(m.publish(f"dev/d{n % 50}/data", f"{n:04d}".encode(), qos=1, pid=n % 60000 + 1, version=V))
            if n == N // 2:
                killed_at = time.time() - t0
                workers[0].kill()
            time.sleep(0.003)
        last, quiet = -1, 0.0
        while quiet < 1.5:          # wait until the surviving workers have drained their queues
            time.sleep(0.25)
            total = sum(len(w.got) for w in workers)
            quiet = quiet + 0.25 if total == last else 0.0
            last = total
        allmsgs = [x for w in workers for x in w.got]
        unique = set(allmsgs)
        lost = sorted(set(f"{n:04d}" for n in range(N)) - unique)
        print(f"  {ack_delay * 1000:3.0f} ms   w0 {len(workers[0].got):>3}  w1 {len(workers[1].got):>3}  w2 {len(workers[2].got):>3}"
              f"   distinct {len(unique):>3}   duplicates {len(allmsgs) - len(unique)}   lost {len(lost):>3}   first lost {lost[0] if lost else '-'}")
        for w in workers[1:]:
            w.alive = False
        p.close()


print(f"{N} messages at QoS 1 to dev/+/data, about 300 per second; worker w0 is killed halfway through the run")
print("  worker acknowledgement delay, then messages received per worker and the group totals")
for delay in (0.0, 0.005, 0.02, 0.05):
    trial(delay)
