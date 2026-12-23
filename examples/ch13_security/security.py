"""Chapter 13: TLS and client certificates with a real Mosquitto broker and the real mosquitto clients."""
import os
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

CERTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "certs.sh")


NAMES = {}                                  # scratch directory -> the name that the output shows


def tmpdir(name):
    d = tempfile.mkdtemp()
    NAMES[d] = name
    return d


def tidy(text):
    for d, name in NAMES.items():
        text = text.replace(d, name)
    return re.sub(r"/tmp/\w+", "$DIR", text)


def sh(cmd, show=True, timeout=20, env=None):
    if show:
        print("$ " + tidy(cmd))
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout, env=env)
    out = (r.stdout + r.stderr).strip()
    if out and show:
        print(tidy(out))
    return out


def mk(d, *a, **env):
    subprocess.run([CERTS, d, *a], check=True, capture_output=True, env=dict(os.environ, **{k: str(v) for k, v in env.items()}))


def tls_broker(d, extra="", name="tls", files=None):
    port = m.free_port()
    b = m.Broker(extra=f"listener {port} 127.0.0.1\ncafile {d}/ca.crt\ncertfile {d}/server.crt\nkeyfile {d}/server.key\n{extra}", name=name)
    for fname, text in (files or {}).items():
        b.write(fname, text)
    return b.start(), port


def section(t):
    print(f"\n== {t}")


section("A TLS listener and what a client sees when something is wrong")
good = tmpdir("$DIR")
mk(good, "d1", "d2")
b, port = tls_broker(good)
sh(f"mosquitto_pub -p {port} --cafile {good}/ca.crt -t dev/d1/temp -m 21.5 -d 2>&1 | head -3")
other = tmpdir("$OTHER_CA")
mk(other)
sh(f"mosquitto_pub -d -p {port} --cafile {other}/ca.crt -t dev/d1/temp -m 21.5 2>&1 | grep -E 'CONNACK|rror'")
sh(f"mosquitto_pub -d -h 127.0.0.1 -p {port} -t dev/d1/temp -m 21.5 2>&1 | grep -E 'CONNACK|rror'")
b.close()

names = tmpdir("$DIR")
mk(names, SERVER_CN="broker.example")
b, port = tls_broker(names)
sh(f"mosquitto_pub -d -h localhost -p {port} --cafile {names}/ca.crt -t dev/d1/temp -m 21.5 2>&1 | grep -E 'CONNACK|rror'")
sh(f"mosquitto_pub -h localhost -p {port} --cafile {names}/ca.crt --insecure -t dev/d1/temp -m 21.5 -d 2>&1 | grep -E 'CONNACK|rror'")
b.close()

section("The clock of the device is part of the certificate check")
short = tmpdir("$DIR")
mk(short, DAYS=30)
b, port = tls_broker(short)
print("the server certificate is valid for 30 days from today; today is " + sh("date -u +%Y-%m-%d", show=False))
base = f"mosquitto_pub -d -h localhost -p {port} --cafile {short}/ca.crt -t dev/d1/temp -m 21.5"
for label, ft in (("the clock is right", ""), ("the clock is at the epoch, 1970-01-01", "faketime '1970-01-01 00:00:10' "),
                  ("the clock is 60 days ahead", "faketime -f '+60d' ")):
    cmd = ft + base
    print(f"\n{label}\n$ " + tidy(cmd) + " 2>&1 | grep -E 'CONNACK|rror'")
    r = subprocess.run(cmd + " 2>&1 | grep -E 'CONNACK|rror'; exit ${PIPESTATUS[0]}", shell=True, executable="/bin/bash", capture_output=True, text=True, timeout=20)
    print(tidy(r.stdout.strip()))
    print(f"exit status {r.returncode}")
b.close()

section("The same check by openssl, which names the reason")
for label, at in (("1970-01-01", "0"), ("60 days ahead", str(int(time.time()) + 60 * 86400))):
    out = subprocess.run(f"openssl verify -attime {at} -CAfile {short}/ca.crt {short}/server.crt", shell=True, capture_output=True, text=True)
    print(f"  clock {label}: " + " / ".join(tidy(l.strip()) for l in (out.stdout + out.stderr).strip().splitlines()))

section("Client certificates: the identity is the certificate")
b, port = tls_broker(good, extra="require_certificate true\nuse_identity_as_username true\nacl_file {dir}/acl", files={"acl": "pattern readwrite dev/%u/#\npattern write resp/#\n"})
tail = f"-p {port} --cafile {good}/ca.crt"
sh(f"mosquitto_pub -d {tail} -t dev/d1/temp -m 1 2>&1 | grep -E 'CONNACK|rror'")
sh(f"mosquitto_pub {tail} --cert {good}/d1.crt --key {good}/d1.key -i d1 -t dev/d1/temp -m 21.5 -d 2>&1 | grep -E 'CONNACK|PUBLISH'")
sh(f"mosquitto_pub {tail} --cert {good}/d1.crt --key {good}/d1.key -i d1 -t dev/d2/temp -m 99 -q 1 -d 2>&1 | grep -E 'PUBACK|Denied|PUBLISH'")
rogue = tmpdir("$OTHER_CA")
mk(rogue, "d1")
sh(f"mosquitto_pub {tail} --cert {rogue}/d1.crt --key {rogue}/d1.key -i d1 -t dev/d1/temp -m 1 -d 2>&1 | grep -E 'CONNACK|rror'")
print("broker log:")
for l in b.log():
    if "Denied" in l or "certificate" in l.lower() or "peer" in l.lower() or "ssl" in l.lower():
        print("  " + re.sub(r"auto-[0-9A-F-]+", "auto-...", l))
b.close()

section("What a handshake costs: bytes on the wire and CPU time of the broker")


def handshake_bytes(d, version, resume=False):
    b, port = tls_broker(d)
    px = m.Proxy(port)
    ctx = ssl.create_default_context(cafile=f"{d}/ca.crt")
    if version == "tlsv1.2":
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    s = ctx.wrap_socket(socket.create_connection(("127.0.0.1", px.port)), server_hostname="localhost")
    s.sendall(m.connect("d1", 60))
    s.recv(10)
    time.sleep(0.2)
    first = (px.bytes("C>B"), px.bytes("B>C"), s.version())
    sess = s.session
    s.close()
    time.sleep(0.2)
    c0, s0 = px.bytes("C>B"), px.bytes("B>C")
    s2 = ctx.wrap_socket(socket.create_connection(("127.0.0.1", px.port)), server_hostname="localhost", session=sess)
    s2.sendall(m.connect("d1", 60))
    s2.recv(10)
    time.sleep(0.2)
    second = (px.bytes("C>B") - c0, px.bytes("B>C") - s0, s2.session_reused)
    s2.close()
    px.close()
    b.close()
    return first, second


print("client TLS library: " + ssl.OPENSSL_VERSION)
rsa = tempfile.mkdtemp()
mk(rsa, "d1", KEYTYPE="rsa")
print(f"{'server key':<12} {'TLS':<8} {'client sent':>12} {'broker sent':>12}  second connection with the saved session: sent, received, resumed")
for label, d in (("EC P-256", good), ("RSA 2048", rsa)):
    for ver in ("tlsv1.3", "tlsv1.2"):
        f, s2 = handshake_bytes(d, ver)
        print(f"{label:<12} {f[2]:<8} {f[0]:>12} {f[1]:>12}  {s2[0]:>6} {s2[1]:>6} {s2[2]}")

print("\nTLS 1.3, EC P-256 server key: what the client sends depends on the groups that it offers")
print(f"{'groups offered by the client':<34} {'client sent':>12} {'broker sent':>12}")
for label, curve in (("the OpenSSL defaults", None), ("P-256 only", "prime256v1"), ("X25519 only", "X25519")):
    b, port = tls_broker(good)
    px = m.Proxy(port)
    ctx = ssl.create_default_context(cafile=f"{good}/ca.crt")
    if curve:
        ctx.set_ecdh_curve(curve)
    s = ctx.wrap_socket(socket.create_connection(("127.0.0.1", px.port)), server_hostname="localhost")
    s.sendall(m.connect("d1", 60))
    s.recv(10)
    time.sleep(0.2)
    print(f"{label:<34} {px.bytes('C>B'):>12} {px.bytes('B>C'):>12}")
    s.close()
    px.close()
    b.close()

print("\nbroker CPU time for 300 sequential connections, each with a full handshake and a CONNECT")
for label, d in (("EC P-256", good), ("RSA 2048", rsa)):
    b, port = tls_broker(d)
    ctx = ssl.create_default_context(cafile=f"{d}/ca.crt")
    stat = lambda: [int(x) for x in open(f"/proc/{b.proc.pid}/stat").read().split(")")[1].split()[11:13]]
    u0, s0 = stat()
    for i in range(300):
        s = ctx.wrap_socket(socket.create_connection(("127.0.0.1", port)), server_hostname="localhost")
        s.sendall(m.connect(f"c{i}", 60))
        s.recv(10)
        s.close()
    u1, s1 = stat()
    hz = os.sysconf("SC_CLK_TCK")
    print(f"  {label}: {(u1 - u0 + s1 - s0) / hz * 1000 / 300:.2f} ms of broker CPU per connection")
    b.close()
