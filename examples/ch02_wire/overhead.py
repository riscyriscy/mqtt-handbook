"""Chapter 2: what one small PUBLISH costs on the wire over TCP and over TLS."""
import os
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
import mqttlab as m  # noqa: E402


def pcap_packets(path):
    data = open(path, "rb").read()
    off = 24
    out = []
    while off < len(data):
        _, _, incl, _ = struct.unpack("<IIII", data[off:off + 16])
        pkt = data[off + 16:off + 16 + incl]
        off += 16 + incl
        ip = pkt[14:]
        ihl = (ip[0] & 15) * 4
        total = struct.unpack(">H", ip[2:4])[0]
        tcp = ip[ihl:]
        sport, dport = struct.unpack(">HH", tcp[:4])
        thl = (tcp[12] >> 4) * 4
        flags = tcp[13]
        out.append((sport, dport, total, thl, total - ihl - thl, flags))
    return out


def flagstr(f):
    return "".join(n for bit, n in ((2, "S"), (1, "F"), (4, "R"), (8, "P"), (16, "A")) if f & bit) or "-"


def tcp_part():
    with m.Broker() as b:
        c = m.RawClient(b.port)
        c.send(m.connect("d1", 60))
        c.recv_packet()
        time.sleep(0.3)
        pcap = tempfile.mktemp(suffix=".pcap")
        cap = subprocess.Popen(["tcpdump", "-i", "lo", "--immediate-mode", "-n", "-U", "-w", pcap, "tcp", "port", str(b.port)],
                               stderr=subprocess.DEVNULL)
        time.sleep(0.5)
        c.send(m.publish("t/a", b"21.5"))
        time.sleep(0.3)
        cap.terminate()
        cap.wait()
        c.close()
        pk = pcap_packets(pcap)
        print("one QoS 0 PUBLISH of 11 bytes on a connection that is already open (Linux loopback, TCP timestamps on)")
        print("dir  flags  IP length  TCP header  MQTT bytes")
        total = 0
        for sport, dport, tot, thl, pay, fl in pk:
            d = "C>B" if dport == b.port else "B>C"
            print(f"{d}  {flagstr(fl):<5}  {tot:>9}  {thl:>10}  {pay:>10}")
            total += tot
        print(f"{len(pk)} IP packets, {total} bytes at the IP level for 11 bytes of MQTT")


def tls_part():
    d = tempfile.mkdtemp()
    subprocess.run([os.path.join(HERE, "..", "..", "tools", "certs.sh"), d], check=True)
    extra = f"listener {{p}} 127.0.0.1\ncafile {d}/ca.crt\ncertfile {d}/server.crt\nkeyfile {d}/server.key\n"
    tls_port = m.free_port()
    with m.Broker(extra=extra.format(p=tls_port)) as b:
        px = m.Proxy(tls_port)
        ctx = ssl.create_default_context(cafile=f"{d}/ca.crt")
        raw = socket.create_connection(("127.0.0.1", px.port))
        s = ctx.wrap_socket(raw, server_hostname="localhost")
        print(f"TLS version {s.version()}, cipher {s.cipher()[0]}")
        px.log.clear()
        time.sleep(0.1)
        s.sendall(m.connect("d1", 60))
        s.recv(100)
        time.sleep(0.2)
        mark = len(px.log)
        s.sendall(m.publish("t/a", b"21.5"))
        time.sleep(0.3)
        s.close()
        recs = []
        for t, tag, data in px.log[mark:]:
            if tag == "C>B":
                i = 0
                while i + 5 <= len(data):
                    ln = struct.unpack(">H", data[i + 3:i + 5])[0]
                    recs.append((data[i], ln))
                    i += 5 + ln
        print("records sent by the client after the connection was open (type 23 is application data):")
        for typ, ln in recs:
            print(f"  type {typ}, length field {ln}, bytes on the wire {ln + 5}")
        pub = recs[0][1] + 5
        print(f"the PUBLISH of 11 bytes became {pub} bytes: 5 header + 11 + 1 inner type + 16 tag = {5 + 11 + 1 + 16}")
        px.close()


if __name__ == "__main__":
    tcp_part()
    print()
    tls_part()
