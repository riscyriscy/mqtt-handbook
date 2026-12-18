"""Read a tcpdump capture (pcap file, Ethernet framing as written for the lo interface) and print the MQTT packets it
carries, one line each, with the time since the first packet and the direction. Usage: mqttpcap.py FILE PORT [VERSION]"""
import struct
import sys

import mqttlab as m


def mqtt_packets(path, port, version=4):
    data = open(path, "rb").read()
    magic = struct.unpack("<I", data[:4])[0]
    ns = magic == 0xA1B23C4D                               # nanosecond or microsecond time stamps
    off, t0, streams, out = 24, None, {}, []
    while off < len(data):
        sec, frac, incl, _ = struct.unpack("<IIII", data[off:off + 16])
        pkt = data[off + 16:off + 16 + incl]
        off += 16 + incl
        ts = sec + frac / (1e9 if ns else 1e6)
        t0 = ts if t0 is None else t0
        ip = pkt[14:]
        ihl = (ip[0] & 15) * 4
        total = struct.unpack(">H", ip[2:4])[0]
        tcp = ip[ihl:total]
        sport, dport = struct.unpack(">HH", tcp[:4])
        payload = tcp[(tcp[12] >> 4) * 4:]
        if not payload:
            continue
        direction = "C>B" if dport == port else "B>C"
        buf = streams.setdefault(direction, bytearray())
        buf += payload
        while len(buf) >= 2:                               # split the byte stream into MQTT packets
            try:
                n, i = m.read_varint(bytes(buf), 1)
            except IndexError:
                break
            if len(buf) < i + n:
                break
            out.append((ts - t0, direction, bytes(buf[:i + n])))
            del buf[:i + n]
    return out


def main():
    path, port = sys.argv[1], int(sys.argv[2])
    version = int(sys.argv[3]) if len(sys.argv) > 3 else 4
    for t, d, pkt in mqtt_packets(path, port, version):
        print(f"{t:7.3f} s  {d}  {m.describe(pkt, version)}")


if __name__ == "__main__":
    main()
