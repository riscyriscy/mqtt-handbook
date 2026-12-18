"""Chapter 14: what one reading costs on the wire, counted from a packet capture at the IP level (both directions),
for QoS 0 and QoS 1, plain TCP and TLS 1.3, with a 9 byte and a 54 byte payload. Linux loopback, TCP timestamps on."""
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
sys.path.insert(0, os.path.join(HERE, "..", "ch02_wire"))
import mqttlab as m  # noqa: E402
from overhead import pcap_packets  # noqa: E402

TOPIC = "dev/d1/telemetry"
PAYLOADS = {9: b"\x00" * 9, 54: b'{"t":21.5,"h":48.2,"p":1013.2,"v":3.31,"rssi":-67}'[:54].ljust(54, b" ")}
READS = 20


def capture(port, action):
    pcap = tempfile.mktemp(suffix=".pcap")
    cap = subprocess.Popen(["tcpdump", "-i", "lo", "--immediate-mode", "-n", "-U", "-w", pcap, "tcp", "port", str(port)],
                           stderr=subprocess.DEVNULL)
    time.sleep(0.6)
    action()
    time.sleep(0.5)
    cap.terminate()
    cap.wait()
    return pcap_packets(pcap)


class Plain:
    def __init__(self, port):
        self.c = m.RawClient(port)

    def send(self, b):
        self.c.send(b)

    def recv(self):
        return self.c.recv_packet(2)

    def close(self):
        self.c.close()


class Tls:
    def __init__(self, port, ca):
        ctx = ssl.create_default_context(cafile=ca)
        self.s = ctx.wrap_socket(socket.create_connection(("127.0.0.1", port)), server_hostname="localhost")
        self.s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.s.settimeout(2)

    def send(self, b):
        self.s.sendall(b)

    def recv(self):
        return self.s.recv(100)

    def close(self):
        self.s.close()


def measure(conn, port, qos, size):
    conn.send(m.connect("d1", 60))
    conn.recv()
    time.sleep(0.5)

    def go():
        for i in range(READS):
            conn.send(m.publish(TOPIC, PAYLOADS[size], qos=qos, pid=i + 1 if qos else 0))
            if qos:
                conn.recv()
            time.sleep(0.05)

    pk = capture(port, go)
    return sum(p[2] for p in pk) / READS, len(pk) / READS


def main():
    d = tempfile.mkdtemp()
    subprocess.run([os.path.join(HERE, "..", "..", "tools", "certs.sh"), d], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    tls_port = m.free_port()
    extra = f"listener {tls_port} 127.0.0.1\ncafile {d}/ca.crt\ncertfile {d}/server.crt\nkeyfile {d}/server.key\n"
    res = {}
    with m.Broker(extra=extra) as b:
        for tls in (False, True):
            for qos in (0, 1):
                for size in (9, 54):
                    conn = Tls(tls_port, f"{d}/ca.crt") if tls else Plain(b.port)
                    res[(tls, qos, size)] = measure(conn, tls_port if tls else b.port, qos, size)
                    conn.close()
                    time.sleep(0.3)
    print(f"one reading published to {TOPIC} on an open connection, {READS} readings averaged per row")
    print("transport  QoS  payload  IP packets  IP bytes  PUBLISH bytes  overhead factor  MB per month at 1 per minute")
    for (tls, qos, size), (byt, pk) in res.items():
        pub = 2 + 2 + len(TOPIC) + (2 if qos else 0) + size
        print(f"{'TLS 1.3' if tls else 'TCP':<9}  {qos:>3}  {size:>7}  {pk:>10.1f}  {byt:>8.0f}  {pub:>13}  {byt / pub:>15.1f}  {byt * 43200 / 1e6:>28.1f}")
    print("a month is 43,200 readings (30 days); IP bytes count both directions, headers and acknowledgements included")


if __name__ == "__main__":
    main()
