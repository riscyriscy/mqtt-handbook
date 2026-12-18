"""Chapter 2: the bytes of a session, captured from real clients through a logging proxy."""
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402


def captured(proxy, tag):
    pkts, rest = m.split_packets(b"".join(d for _, t, d in proxy.log if t == tag))
    assert not rest
    return pkts


def one_session(version_flag, ver):
    with m.Broker() as b:
        px = m.Proxy(b.port)
        subprocess.run(["mosquitto_pub", "-h", "127.0.0.1", "-p", str(px.port), "-V", version_flag, "-i", "d1",
                        "-t", "t/a", "-m", "21.5", "-q", "0", "-k", "60"], check=True, timeout=10)
        time.sleep(0.2)
        out = []
        for p in captured(px, "C>B"):
            out.append(f"{m.hexdump(p)}")
            out.append(f"    {m.describe(p, ver)}")
        mine = [m.connect("d1", 60, True, ver, props=m.prop_u16(0x21, 20) if ver == 5 else b""), m.publish("t/a", b"21.5", version=ver), m.disconnect(ver)]
        got = captured(px, "C>B")
        px.close()
        return out, [a == c for a, c in zip(mine, got)], [len(p) for p in got]


for name, flag, ver in (("MQTT 3.1.1", "mqttv311", 4), ("MQTT 5", "mqttv5", 5)):
    lines, same, sizes = one_session(flag, ver)
    print(f"$ mosquitto_pub -V {flag} -i d1 -t t/a -m 21.5 -q 0 -k 60    ({name}, client to broker)")
    print("\n".join(lines))
    print(f"packets: {len(sizes)}, bytes: {sizes}, total {sum(sizes)}")
    print(f"mqttlab.connect/publish/disconnect produce the same bytes: {same}")
    print()

print("remaining length, 1 to 4 bytes")
for n in (0, 127, 128, 16383, 16384, 2097151, 2097152, 268435455):
    print(f"{n:>10} -> {m.hexdump(m.varint(n))}")
