"""mqttlab: a small laboratory for the examples of The Embedded MQTT Handbook.

It starts and stops a Mosquitto broker on a free port, builds and decodes MQTT packets byte by byte,
and offers a logging TCP proxy that can delay or cut a connection. It has no dependency beyond the
Python standard library and the mosquitto program.
"""
from __future__ import annotations

import os
import shutil
import signal
import socket
import subprocess
import tempfile
import threading
import time

PACKET_NAMES = {1: "CONNECT", 2: "CONNACK", 3: "PUBLISH", 4: "PUBACK", 5: "PUBREC", 6: "PUBREL", 7: "PUBCOMP",
                8: "SUBSCRIBE", 9: "SUBACK", 10: "UNSUBSCRIBE", 11: "UNSUBACK", 12: "PINGREQ", 13: "PINGRESP",
                14: "DISCONNECT", 15: "AUTH"}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Broker:
    """A Mosquitto broker in a scratch directory. extra is text added to the configuration."""

    def __init__(self, extra: str = "", port: int | None = None, persistence: bool = False, name: str = "broker"):
        self.port = port or free_port()
        self.dir = tempfile.mkdtemp(prefix=name + "-")
        self.extra = extra
        self.persistence = persistence
        self.proc: subprocess.Popen | None = None
        self.log_path = os.path.join(self.dir, "mosquitto.log")
        self.conf_path = os.path.join(self.dir, "mosquitto.conf")

    def config(self) -> str:
        lines = ["user root", f"listener {self.port} 127.0.0.1", "allow_anonymous true",
                 f"log_dest file {self.log_path}", "log_type all", "log_timestamp false"]
        if self.persistence:
            lines += ["persistence true", f"persistence_location {self.dir}/"]
        return "\n".join(lines) + "\n" + self.extra.replace("{dir}", self.dir) + "\n"

    def write(self, name: str, text: str) -> str:
        """Write a file (an ACL, a password file) into the broker's scratch directory and return its path."""
        path = os.path.join(self.dir, name)
        with open(path, "w") as f:
            f.write(text)
        return path

    def start(self) -> "Broker":
        with open(self.conf_path, "w") as f:
            f.write(self.config())
        self.proc = subprocess.Popen(["mosquitto", "-c", self.conf_path], stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=0.2).close()
                return self
            except OSError:
                time.sleep(0.05)
        raise RuntimeError("broker did not start")

    def stop(self, sig=signal.SIGTERM) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.send_signal(sig)
            self.proc.wait(10)

    def kill9(self) -> None:
        self.stop(signal.SIGKILL)

    def restart(self) -> "Broker":
        self.stop()
        return self.start()

    def log(self) -> list[str]:
        try:
            return open(self.log_path).read().splitlines()
        except FileNotFoundError:
            return []

    def close(self) -> None:
        self.stop()
        shutil.rmtree(self.dir, ignore_errors=True)

    def __enter__(self) -> "Broker":
        return self.start()

    def __exit__(self, *a) -> None:
        self.close()


# ---------------------------------------------------------------- packet building


def varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b, n = n % 128, n // 128
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def read_varint(b: bytes, i: int) -> tuple[int, int]:
    v, mult = 0, 1
    while True:
        c = b[i]
        i += 1
        v += (c & 0x7F) * mult
        if not c & 0x80:
            return v, i
        mult *= 128


def utf8(s: str | bytes) -> bytes:
    s = s.encode() if isinstance(s, str) else s
    return len(s).to_bytes(2, "big") + s


def packet(first: int, body: bytes) -> bytes:
    return bytes([first]) + varint(len(body)) + body


def connect(client_id: str, keepalive: int = 60, clean: bool = True, version: int = 4, will: tuple | None = None,
            user: str | None = None, password: str | None = None, props: bytes = b"") -> bytes:
    flags = 0x02 if clean else 0
    payload = utf8(client_id)
    if will:
        topic, msg, qos, retain = will[:4]
        wprops = will[4] if len(will) > 4 else b""
        flags |= 0x04 | (qos << 3) | (0x20 if retain else 0)
        if version == 5:
            payload += varint(len(wprops)) + wprops
        payload += utf8(topic) + utf8(msg)
    if user is not None:
        flags |= 0x80
        payload += utf8(user)
    if password is not None:
        flags |= 0x40
        payload += utf8(password)
    body = utf8("MQTT") + bytes([version, flags]) + keepalive.to_bytes(2, "big")
    if version == 5:
        body += varint(len(props)) + props
    return packet(0x10, body + payload)


def publish(topic: str, payload: bytes, qos: int = 0, retain: bool = False, dup: bool = False, pid: int = 0,
            version: int = 4, props: bytes = b"") -> bytes:
    first = 0x30 | (0x08 if dup else 0) | (qos << 1) | (1 if retain else 0)
    body = utf8(topic)
    if qos:
        body += pid.to_bytes(2, "big")
    if version == 5:
        body += varint(len(props)) + props
    return packet(first, body + payload)


def ack(kind: int, pid: int, version: int = 4, reason: int | None = None) -> bytes:
    first = {4: 0x40, 5: 0x50, 6: 0x62, 7: 0x70}[kind]
    body = pid.to_bytes(2, "big")
    if version == 5 and reason is not None:
        body += bytes([reason])
        if reason:
            body += b"\x00"
    return packet(first, body)


def subscribe(pid: int, filters: list[tuple[str, int]], version: int = 4, props: bytes = b"") -> bytes:
    body = pid.to_bytes(2, "big")
    if version == 5:
        body += varint(len(props)) + props
    for f, q in filters:
        body += utf8(f) + bytes([q])
    return packet(0x82, body)


def pingreq() -> bytes:
    return b"\xc0\x00"


def disconnect(version: int = 4, reason: int | None = None) -> bytes:
    if version == 5 and reason is not None:
        return packet(0xE0, bytes([reason, 0]))
    return b"\xe0\x00"


def prop_u32(ident: int, v: int) -> bytes:
    return bytes([ident]) + v.to_bytes(4, "big")


def prop_u16(ident: int, v: int) -> bytes:
    return bytes([ident]) + v.to_bytes(2, "big")


def prop_u8(ident: int, v: int) -> bytes:
    return bytes([ident, v])


def prop_str(ident: int, s: str | bytes) -> bytes:
    return bytes([ident]) + utf8(s)


# ---------------------------------------------------------------- decoding

def prop_pair(key: str, value: str) -> bytes:
    """A User Property: two UTF-8 strings."""
    return b"\x26" + utf8(key) + utf8(value)


PROP_NAMES = {0x01: ("Payload Format Indicator", 1), 0x02: ("Message Expiry Interval", 4), 0x03: ("Content Type", "s"),
              0x08: ("Response Topic", "s"), 0x09: ("Correlation Data", "s"), 0x0B: ("Subscription Identifier", "v"),
              0x11: ("Session Expiry Interval", 4), 0x12: ("Assigned Client Identifier", "s"),
              0x13: ("Server Keep Alive", 2), 0x15: ("Authentication Method", "s"), 0x16: ("Authentication Data", "s"),
              0x17: ("Request Problem Information", 1), 0x18: ("Will Delay Interval", 4),
              0x19: ("Request Response Information", 1), 0x1A: ("Response Information", "s"),
              0x1C: ("Server Reference", "s"), 0x1F: ("Reason String", "s"), 0x21: ("Receive Maximum", 2),
              0x22: ("Topic Alias Maximum", 2), 0x23: ("Topic Alias", 2), 0x24: ("Maximum QoS", 1),
              0x25: ("Retain Available", 1), 0x26: ("User Property", "p"), 0x27: ("Maximum Packet Size", 4),
              0x28: ("Wildcard Subscription Available", 1), 0x29: ("Subscription Identifiers Available", 1),
              0x2A: ("Shared Subscription Available", 1)}


def decode_props(b: bytes, i: int) -> tuple[list[str], int]:
    n, i = read_varint(b, i)
    end = i + n
    out = []
    while i < end:
        ident = b[i]
        i += 1
        name, kind = PROP_NAMES.get(ident, (f"0x{ident:02X}", 1))
        if kind == "s":
            ln = int.from_bytes(b[i:i + 2], "big")
            val = b[i + 2:i + 2 + ln]
            i += 2 + ln
            if ident == 0x09:
                val = "0x" + val.hex()
            else:
                try:
                    val = val.decode()
                except UnicodeDecodeError:
                    val = val.hex()
        elif kind == "p":
            ln = int.from_bytes(b[i:i + 2], "big")
            k = b[i + 2:i + 2 + ln].decode()
            i += 2 + ln
            ln = int.from_bytes(b[i:i + 2], "big")
            v = b[i + 2:i + 2 + ln].decode()
            i += 2 + ln
            val = f"{k}={v}"
        elif kind == "v":
            val, i = read_varint(b, i)
        else:
            val = int.from_bytes(b[i:i + kind], "big")
            i += kind
        out.append(f"{name} = {val}")
    return out, end


def split_packets(buf: bytes) -> tuple[list[bytes], bytes]:
    """Splits a byte stream into whole packets. Returns the packets and the bytes that remain."""
    pkts = []
    i = 0
    while i < len(buf):
        if i + 1 >= len(buf):
            break
        try:
            n, j = read_varint(buf, i + 1)
        except IndexError:
            break
        if j + n > len(buf):
            break
        pkts.append(buf[i:j + n])
        i = j + n
    return pkts, buf[i:]


def describe(pkt: bytes, version: int = 4) -> str:
    """One line per packet, naming the fields."""
    t, flags = pkt[0] >> 4, pkt[0] & 0x0F
    n, i = read_varint(pkt, 1)
    body = pkt[i:i + n]
    name = PACKET_NAMES.get(t, f"type {t}")
    d = f"{name} flags={flags:04b} len={n}"
    if t == 3:
        qos, retain, dup = (flags >> 1) & 3, flags & 1, (flags >> 3) & 1
        tl = int.from_bytes(body[:2], "big")
        topic = body[2:2 + tl].decode(errors="replace")
        j = 2 + tl
        pid = None
        if qos:
            pid = int.from_bytes(body[j:j + 2], "big")
            j += 2
        extra = []
        if version == 5:
            pr, j = decode_props(body, j)
            extra = pr
        pay = body[j:]
        d += f" topic={topic!r} qos={qos} retain={retain} dup={dup}" + (f" id={pid}" if pid is not None else "")
        d += f" payload={pay[:40]!r}" + (f" props=[{'; '.join(extra)}]" if extra else "")
    elif t == 1:
        pl = int.from_bytes(body[:2], "big")
        lvl = body[2 + pl]
        cf = body[3 + pl]
        ka = int.from_bytes(body[4 + pl:6 + pl], "big")
        d += f" level={lvl} connect_flags={cf:08b} keepalive={ka}"
        if lvl == 5:
            pr, _ = decode_props(body, 6 + pl)
            if pr:
                d += f" props=[{'; '.join(pr)}]"
    elif t == 2:
        d += f" session_present={body[0] & 1} code=0x{body[1]:02X}"
        if version == 5 and len(body) > 2:
            pr, _ = decode_props(body, 2)
            d += f" props=[{'; '.join(pr)}]"
    elif t in (4, 5, 6, 7):
        d += f" id={int.from_bytes(body[:2], 'big')}"
        if version == 5 and len(body) > 2:
            d += f" reason=0x{body[2]:02X}"
    elif t == 9:
        d += f" id={int.from_bytes(body[:2], 'big')}"
        j = 2
        if version == 5:
            _, j = decode_props(body, 2)
        d += " granted=" + ",".join(f"0x{c:02X}" for c in body[j:])
    elif t == 8:
        d += f" id={int.from_bytes(body[:2], 'big')}"
    elif t == 14 and version == 5 and body:
        d += f" reason=0x{body[0]:02X}"
        if len(body) > 1:
            pr, _ = decode_props(body, 1)
            if pr:
                d += f" props=[{'; '.join(pr)}]"
    return d


def hexdump(b: bytes) -> str:
    return " ".join(f"{x:02X}" for x in b)


# ---------------------------------------------------------------- raw client


class RawClient:
    """A client made of a socket and the packet functions above. It does only what a script asks."""

    def __init__(self, port: int, host: str = "127.0.0.1", timeout: float = 3.0, nodelay: bool = True):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        if nodelay:
            self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.buf = b""
        self.sent: list[bytes] = []
        self.received: list[bytes] = []

    def send(self, data: bytes) -> bytes:
        self.sock.sendall(data)
        self.sent.append(data)
        return data

    def recv_packet(self, timeout: float | None = 3.0) -> bytes | None:
        """Returns the next whole packet, or None on timeout. Returns b'' when the broker closed the connection."""
        end = time.monotonic() + (timeout if timeout is not None else 1e9)
        while True:
            pkts, rest = split_packets(self.buf)
            if pkts:
                self.buf = self.buf[len(pkts[0]):]
                self.received.append(pkts[0])
                return pkts[0]
            left = end - time.monotonic()
            if left <= 0:
                return None
            self.sock.settimeout(left)
            try:
                d = self.sock.recv(4096)
            except socket.timeout:
                return None
            except OSError:
                return b""
            if not d:
                return b""
            self.buf += d

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


# ---------------------------------------------------------------- logging proxy


class Proxy:
    """A TCP proxy between a client and the broker. It records every chunk with a time and a direction,
    and it can add a delay to each chunk, hold traffic (a half-open link), or cut every connection."""

    def __init__(self, target_port: int, port: int | None = None):
        self.target = target_port
        self.port = port or free_port()
        self.log: list[tuple[float, str, bytes]] = []
        self.delay = 0.0
        self.hold = False
        self.drop_to_client = False
        self.down = False
        self.conns: list[socket.socket] = []
        self.t0 = time.monotonic()
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", self.port))
        self.srv.listen(16)
        self.alive = True
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while self.alive:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            if self.down:                  # the link is down: refuse the connection
                c.close()
                continue
            try:
                s = socket.create_connection(("127.0.0.1", self.target))
            except OSError:
                c.close()
                continue
            self.conns += [c, s]
            threading.Thread(target=self._pump, args=(c, s, "C>B"), daemon=True).start()
            threading.Thread(target=self._pump, args=(s, c, "B>C"), daemon=True).start()

    def _pump(self, src: socket.socket, dst: socket.socket, tag: str) -> None:
        try:
            while self.alive:
                d = src.recv(65536)
                if not d:
                    break
                self.log.append((time.monotonic() - self.t0, tag, d))
                while self.hold:
                    time.sleep(0.01)
                if self.delay:
                    time.sleep(self.delay)
                if tag == "B>C" and self.drop_to_client:
                    continue
                dst.sendall(d)
        except OSError:
            pass
        finally:
            for x in (src, dst):
                try:
                    x.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def cut(self) -> None:
        """Closes every connection with a reset-free shutdown, as a NAT that forgot the flow would not. Use
        hold or drop_to_client for a silent loss."""
        for c in self.conns:
            try:
                c.shutdown(socket.SHUT_RDWR)
                c.close()
            except OSError:
                pass
        self.conns = []

    def close(self) -> None:
        self.alive = False
        self.cut()
        try:
            self.srv.close()
        except OSError:
            pass

    def bytes(self, tag: str) -> int:
        return sum(len(d) for _, t, d in self.log if t == tag)


def now_ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)


class Watcher:
    """A raw client that subscribes to some filters, acknowledges every PUBLISH and records what it sees, with the
    time in seconds since t0."""

    def __init__(self, port: int, filters: list[str], t0: float, version: int = 5, client_id: str = "watch"):
        self.t0, self.version, self.rows = t0, version, []
        self.c = RawClient(port)
        self.c.send(connect(client_id, 60, True, version=version))
        self.c.recv_packet()
        self.c.send(subscribe(1, [(f, 1) for f in filters], version))
        self.c.recv_packet()
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        while True:
            p = self.c.recv_packet(None)
            if not p:
                return
            if p[0] >> 4 == 3 and (p[0] >> 1) & 3 == 1:
                _, i = read_varint(p, 1)
                tl = int.from_bytes(p[i:i + 2], "big")
                try:
                    self.c.send(ack(4, int.from_bytes(p[i + 2 + tl:i + 4 + tl], "big"), self.version))
                except OSError:
                    return
            self.rows.append((time.time() - self.t0, describe(p, self.version)))

    def close(self) -> None:
        self.c.close()
