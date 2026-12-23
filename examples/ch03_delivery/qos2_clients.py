"""Chapter 3: QoS 2 through two real client libraries (libmosquitto through mosquitto_pub and mosquitto_sub, and Paho for Python)
against Mosquitto. tcpdump records the session and tshark lists the packets and their IP-level sizes."""
import os
import re
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402
import paho.mqtt.client as paho  # noqa: E402


def packets(pcap, port):
    r = subprocess.run(["tshark", "-r", pcap, "-d", f"tcp.port=={port},mqtt", "-Y", "mqtt", "-T", "fields", "-e", "ip.src", "-e", "ip.len", "-e", "mqtt.msgtype", "-e", "_ws.col.info", "-E", "separator=/t"], capture_output=True, text=True).stdout
    rows = []
    for line in r.splitlines():
        src, ln, _, info = line.split("\t")
        rows.append((src, int(ln), info))
    return rows


def capture(b, work, name):
    pcap = f"{work}/{name}.pcap"
    cap = subprocess.Popen(["tcpdump", "-i", "lo", "--immediate-mode", "-n", "-U", "-w", pcap, "tcp", "port", str(b.port)], stderr=subprocess.DEVNULL)
    time.sleep(0.5)
    return cap, pcap


def show(title, cap, pcap, port, keep):
    time.sleep(0.5)
    cap.terminate()
    cap.wait()
    print(f"\n== {title}")
    tot = 0
    n = 0
    for src, ln, info in packets(pcap, port):
        if any(k in info for k in keep):
            print(f"  {ln:>4} B  {info}")
            tot += ln
            n += 1
    print(f"  {n} packets, {tot} bytes at the IP level, both hops together")


KEEP = ("Publish", "PUBREC", "Publish Received", "Publish Release", "Publish Complete", "Publish Ack")

with m.Broker() as b:
    work = tempfile.mkdtemp()
    sub = subprocess.Popen(["mosquitto_sub", "-p", str(b.port), "-i", "reader", "-t", "dev/d1/telemetry", "-q", "2", "-c", "-v"], stdout=subprocess.PIPE, text=True)
    time.sleep(0.5)
    cap, pcap = capture(b, work, "mosq")
    subprocess.run(["mosquitto_pub", "-p", str(b.port), "-i", "writer", "-t", "dev/d1/telemetry", "-m", '{"t":21.5}', "-q", "2"], check=True)
    time.sleep(0.5)
    sub.terminate()
    out = sub.stdout.read().strip()
    show("libmosquitto (mosquitto_pub and mosquitto_sub, both at QoS 2)", cap, pcap, b.port, KEEP)
    print(f"  the subscriber printed: {out}")

with m.Broker() as b:
    work = tempfile.mkdtemp()
    got = []
    s = paho.Client(paho.CallbackAPIVersion.VERSION2, client_id="reader", protocol=paho.MQTTv5)
    s.on_message = lambda c, u, msg: got.append((msg.topic, msg.qos, bytes(msg.payload)))
    s.connect("127.0.0.1", b.port)
    s.subscribe("dev/d1/telemetry", 2)
    s.loop_start()
    time.sleep(0.5)
    cap, pcap = capture(b, work, "paho")
    p = paho.Client(paho.CallbackAPIVersion.VERSION2, client_id="writer", protocol=paho.MQTTv5)
    p.connect("127.0.0.1", b.port)
    p.loop_start()
    info = p.publish("dev/d1/telemetry", b'{"t":21.5}', qos=2)
    info.wait_for_publish(5)
    time.sleep(0.5)
    p.loop_stop()
    p.disconnect()
    s.loop_stop()
    show("Paho for Python (MQTT 5, both at QoS 2)", cap, pcap, b.port, KEEP)
    print(f"  the subscriber received: {got}")

# a device that restarts in the middle of the exchange: the PUBLISH reached the broker, the PUBREC was lost
with m.Broker() as b:
    ob = m.RawClient(b.port)
    ob.send(m.connect("reader", 60, True))
    ob.recv_packet()
    ob.send(m.subscribe(1, [("dev/d1/telemetry", 2)]))
    ob.recv_packet()
    c = m.RawClient(b.port)
    c.send(m.connect("writer", 60, False))
    c.recv_packet()
    c.send(m.publish("dev/d1/telemetry", b"x", qos=2, pid=7))
    print("\n== a QoS 2 publisher gets the PUBREC, drops the connection before it sends the PUBREL, reconnects with its session and sends the same PUBLISH again with DUP")
    print("  broker answers the first PUBLISH with: " + m.describe(c.recv_packet()))
    c.sock.close()
    c = m.RawClient(b.port)
    c.send(m.connect("writer", 60, False))
    print("  CONNACK: " + m.describe(c.recv_packet()))
    c.send(m.publish("dev/d1/telemetry", b"x", qos=2, pid=7, dup=True))
    print("  broker answers the repeated PUBLISH with: " + m.describe(c.recv_packet()))
    c.send(m.ack(6, 7))
    print("  PUBREL answered with: " + m.describe(c.recv_packet()))
    n = 0
    while True:
        p = ob.recv_packet(1)
        if not p:
            break
        if p[0] >> 4 == 3:
            n += 1
    print(f"  the subscriber received {n} PUBLISH packet for the message")
