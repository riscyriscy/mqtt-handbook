"""Chapter 2: the other packets of a session (SUBSCRIBE, SUBACK, QoS 1 PUBLISH, PUBACK, PINGREQ, PINGRESP, UNSUBSCRIBE),
captured from real clients through a logging proxy."""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

with m.Broker() as b:
    px = m.Proxy(b.port)
    # A subscriber with a keep-alive of 5 s, left idle long enough for one PINGREQ, then a QoS 1 publisher.
    sub = subprocess.Popen(["mosquitto_sub", "-p", str(px.port), "-V", "mqttv311", "-i", "s1", "-t", "t/a", "-q", "1", "-k", "5", "-C", "1"],
                           stdout=subprocess.DEVNULL)
    time.sleep(6.5)
    subprocess.run(["mosquitto_pub", "-p", str(px.port), "-V", "mqttv311", "-i", "p1", "-t", "t/a", "-m", "21.5", "-q", "1"], check=True, timeout=10)
    sub.wait(timeout=10)
    time.sleep(0.2)
    # The log holds the bytes of both clients in order; split each direction into packets and print them in time order.
    events = []
    for t, tag, data in px.log:
        events.append((t, tag, data))
    streams = {"C>B": b"", "B>C": b""}
    print("$ mosquitto_sub -V mqttv311 -i s1 -t t/a -q 1 -k 5 -C 1  and  mosquitto_pub -V mqttv311 -i p1 -t t/a -m 21.5 -q 1")
    print("dir  bytes")
    for t, tag, data in events:
        pkts, rest = m.split_packets(data)
        for p in pkts:
            print(f"{tag}  {m.hexdump(p):<45}  {m.describe(p, 4)}")
    px.close()
