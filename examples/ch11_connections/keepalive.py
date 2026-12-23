"""Chapter 11: what the keepalive costs. Measures one PINGREQ and PINGRESP on the wire, then multiplies."""
import importlib.util
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
import mqttlab as m  # noqa: E402

spec = importlib.util.spec_from_file_location("overhead", os.path.join(HERE, "..", "ch02_wire", "overhead.py"))
oh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(oh)

with m.Broker() as b:
    c = m.RawClient(b.port)
    c.send(m.connect("d1", 60))
    c.recv_packet()
    time.sleep(0.3)
    pcap = tempfile.mktemp(suffix=".pcap")
    cap = subprocess.Popen(["tcpdump", "-i", "lo", "--immediate-mode", "-n", "-U", "-w", pcap, "tcp", "port", str(b.port)], stderr=subprocess.DEVNULL)
    time.sleep(0.5)
    c.send(m.pingreq())
    c.recv_packet()
    time.sleep(0.5)
    cap.terminate()
    cap.wait()
    c.close()
    pk = oh.pcap_packets(pcap)
    print("one PINGREQ and its PINGRESP over TCP (Linux loopback, TCP timestamps on)")
    print("dir  flags  IP length  MQTT bytes")
    tcp_total = 0
    for sport, dport, tot, thl, pay, fl in pk:
        print(f"{'C>B' if dport == b.port else 'B>C'}  {oh.flagstr(fl):<5}  {tot:>9}  {pay:>10}")
        tcp_total += tot
    print(f"{len(pk)} IP packets, {tcp_total} bytes at the IP level")

d = tempfile.mkdtemp()
subprocess.run([os.path.join(HERE, "..", "..", "tools", "certs.sh"), d], check=True, capture_output=True)
tls_port = m.free_port()
with m.Broker(extra=f"listener {tls_port} 127.0.0.1\ncafile {d}/ca.crt\ncertfile {d}/server.crt\nkeyfile {d}/server.key\n") as b:
    px = m.Proxy(tls_port)
    ctx = ssl.create_default_context(cafile=f"{d}/ca.crt")
    s = ctx.wrap_socket(socket.create_connection(("127.0.0.1", px.port)), server_hostname="localhost")
    s.sendall(m.connect("d1", 60))
    s.recv(100)
    time.sleep(0.3)
    c0, s0 = px.bytes("C>B"), px.bytes("B>C")
    s.sendall(m.pingreq())
    s.recv(10)
    time.sleep(0.3)
    tls_c, tls_s = px.bytes("C>B") - c0, px.bytes("B>C") - s0
    print(f"\nthe same exchange over TLS 1.3: client sent {tls_c} bytes, broker sent {tls_s} bytes in TLS records (TCP headers not counted here)")
    s.close()
    px.close()

with m.Broker(extra=f"listener {tls_port} 127.0.0.1\ncafile {d}/ca.crt\ncertfile {d}/server.crt\nkeyfile {d}/server.key\n") as b:
    ctx = ssl.create_default_context(cafile=f"{d}/ca.crt")
    s = ctx.wrap_socket(socket.create_connection(("127.0.0.1", tls_port)), server_hostname="localhost")
    s.sendall(m.connect("d1", 60))
    s.recv(100)
    time.sleep(0.5)
    pcap = tempfile.mktemp(suffix=".pcap")
    cap = subprocess.Popen(["tcpdump", "-i", "lo", "--immediate-mode", "-n", "-U", "-w", pcap, "tcp", "port", str(tls_port)], stderr=subprocess.DEVNULL)
    time.sleep(0.5)
    s.sendall(m.pingreq())
    s.recv(10)
    time.sleep(0.5)
    cap.terminate()
    cap.wait()
    s.close()
    pk = oh.pcap_packets(pcap)
    tls_ip = sum(x[2] for x in pk)
    print(f"over TLS 1.3 on the wire: {len(pk)} IP packets, {tls_ip} bytes at the IP level")

print("\nbytes per day spent on keepalive alone, from the measured sizes: TCP %d bytes per exchange at the IP level, TLS %d bytes per exchange at the IP level (%d of them in TLS records)" % (tcp_total, tls_ip, tls_c + tls_s))
print(f"{'keepalive':>10} {'exchanges/day':>14} {'TCP KB/day':>11} {'TLS KB/day':>11}")
for ka in (15, 30, 60, 300, 1200):
    n = 86400 // ka
    print(f"{ka:>9}s {n:>14} {n * tcp_total / 1000:>11.0f} {n * tls_ip / 1000:>11.0f}")
