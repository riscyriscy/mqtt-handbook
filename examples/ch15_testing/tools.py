"""Chapter 15: two more instruments. tshark reads a capture with the Wireshark MQTT dissector, and mosquitto_rr sends one request and waits for its reply."""
import os
import re
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

V = 5


def section(t):
    print(f"\n== {t}")


def sh(cmd, timeout=20, cwd=None, show=None):
    print(show or ("$ " + re.sub(r"-p \d+", "-p $PORT", re.sub(r"port==\d+", "port==$PORT", re.sub(r"/tmp/\w+", "$DIR", cmd)))))
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    print((r.stdout + (r.stderr if r.returncode or "tshark" not in cmd else "")).rstrip())


section("tshark reads the capture of a session")
with m.Broker() as b:
    d = tempfile.mkdtemp()
    pcap = f"{d}/session.pcap"
    cap = subprocess.Popen(["tcpdump", "-i", "lo", "--immediate-mode", "-n", "-U", "-w", pcap, "tcp", "port", str(b.port)], stderr=subprocess.DEVNULL)
    time.sleep(0.5)
    c = m.RawClient(b.port)
    c.send(m.connect("d1", 60, True, version=V, will=("dev/d1/status", b"offline", 1, True)))
    c.recv_packet()
    c.send(m.subscribe(1, [("dev/d1/cmd", 1)], V))
    c.recv_packet()
    c.send(m.publish("dev/d1/telemetry", b'{"t":21.5}', qos=1, pid=2, version=V))
    c.recv_packet()
    c.send(m.pingreq())
    c.recv_packet()
    c.send(m.disconnect(V, 0))
    c.close()
    time.sleep(0.5)
    cap.terminate()
    cap.wait()
    sh(f"tshark -r session.pcap -d tcp.port=={b.port},mqtt -Y mqtt -T fields -e frame.number -e ip.len -e _ws.col.info -E separator=/s", cwd=d, show="$ tshark -r session.pcap -d tcp.port==$PORT,mqtt -Y mqtt -T fields \\\n    -e frame.number -e ip.len -e _ws.col.info -E separator=/s")
    sh(f"tshark -r session.pcap -d tcp.port=={b.port},mqtt -Y mqtt.msgtype==3 -T fields -e mqtt.topic -e mqtt.msg -e mqtt.qos -E separator=/s", cwd=d, show="$ tshark -r session.pcap -d tcp.port==$PORT,mqtt -Y mqtt.msgtype==3 -T fields \\\n    -e mqtt.topic -e mqtt.msg -e mqtt.qos -E separator=/s")

section("mosquitto_rr: one request, one reply")
with m.Broker() as b:
    r = m.RawClient(b.port)
    r.send(m.connect("responder", 60, True, version=V))
    r.recv_packet()
    r.send(m.subscribe(1, [("dev/d1/cmd", 1)], V))
    r.recv_packet()

    def respond():
        p = r.recv_packet(5)
        _, i = m.read_varint(p, 1)
        tl = int.from_bytes(p[i:i + 2], "big")
        i += 2 + tl
        n, j = m.read_varint(p, i)
        props, _ = m.decode_props(p, i)
        rt = [x.split(" = ", 1)[1] for x in props if x.startswith("Response Topic")][0]
        cd = [x for x in props if x.startswith("Correlation Data")]
        rp = m.prop_str(0x09, bytes.fromhex(cd[0].split("0x")[1])) if cd else b""
        r.send(m.publish(rt, b"led=on done", version=V, props=rp))

    t = threading.Thread(target=respond)
    t.start()
    sh(f"mosquitto_rr -p {b.port} -V mqttv5 -t dev/d1/cmd -e dev/d1/reply -m led=on -W 5 2>&1", show="$ mosquitto_rr -p $PORT -V mqttv5 -t dev/d1/cmd -e dev/d1/reply -m led=on -W 5")
    t.join()
