"""Chapter 13, more: a WebSocket listener with TLS, a pre-shared key instead of a certificate, revoked certificates and
the provisioning of a device key."""
import base64
import os
import re
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

CERTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "certs.sh")


def sh(cmd, timeout=20, show=None):
    print("$ " + (show or re.sub(r"-p \d+", "-p $PORT", re.sub(r"/tmp/\w+", "$DIR", cmd))))
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
    out = (r.stdout + r.stderr).strip()
    if out:
        print(re.sub(r"/tmp/\w+", "$DIR", out))


def section(t):
    print(f"\n== {t}")


d = tempfile.mkdtemp()
subprocess.run([CERTS, d, "d1", "d2"], check=True, capture_output=True)
TLS = f"cafile {d}/ca.crt\ncertfile {d}/server.crt\nkeyfile {d}/server.key\n"

section("A WebSocket listener with TLS")
port = m.free_port()
b = m.Broker(extra=f"listener {port} 127.0.0.1\nprotocol websockets\n{TLS}").start()
ctx = ssl.create_default_context(cafile=f"{d}/ca.crt")
s = ctx.wrap_socket(socket.create_connection(("127.0.0.1", port)), server_hostname="localhost")
print(f"TLS handshake with the broker: {s.version()}, {s.cipher()[0]}")
key = base64.b64encode(os.urandom(16)).decode()
s.sendall((f"GET /mqtt HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
           f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Protocol: mqtt\r\n\r\n").encode())
time.sleep(0.3)
print("upgrade answer: " + s.recv(2000).decode().split("\r\n")[0])
pkt = m.connect("web1", 60)
mask = os.urandom(4)
s.sendall(bytes([0x82, 0x80 | len(pkt)]) + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(pkt)))
time.sleep(0.3)
back = s.recv(100)
print("answer to the CONNECT: " + m.describe(back[2:2 + (back[1] & 0x7F)]))
s.close()
b.close()

section("A pre-shared key instead of a certificate")
key = os.urandom(16).hex()
with open(f"{d}/psk", "w") as f:
    f.write(f"d1:{key}\n")
port = m.free_port()
b = m.Broker(extra=f"listener {port} 127.0.0.1\npsk_hint lab\npsk_file {d}/psk\ntls_version tlsv1.2\n").start()
for label, k, ident in (("the right key", key, "d1"), ("a wrong key", "00" * 16, "d1"), ("an unknown identity", key, "other")):
    r = subprocess.run(f"mosquitto_pub -d -p {port} --psk {k} --psk-identity {ident} -i d1 -t dev/d1/temp -m 1 2>&1 | grep -E 'CONNACK|rror'", shell=True, capture_output=True, text=True)
    lines = [x.strip() for x in r.stdout.strip().splitlines()]
    print(f"{label}: " + lines[0] if len(lines) == 1 else f"{label}:\n  " + "\n  ".join(lines))
b.close()

port = m.free_port()
b = m.Broker(extra=f"listener {port} 127.0.0.1\npsk_hint lab\npsk_file {d}/psk\ntls_version tlsv1.2\n").start()
px = m.Proxy(port)
pctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
pctx.check_hostname = False
pctx.verify_mode = ssl.CERT_NONE
pctx.maximum_version = ssl.TLSVersion.TLSv1_2
pctx.set_ciphers("PSK-AES128-GCM-SHA256")
pctx.set_psk_client_callback(lambda hint: ("d1", bytes.fromhex(key)))
s = pctx.wrap_socket(socket.create_connection(("127.0.0.1", px.port)))
s.sendall(m.connect("d1", 60))
s.recv(10)
time.sleep(0.2)
psk = (px.bytes("C>B"), px.bytes("B>C"), s.version())
s.close()
px.close()
b.close()

port = m.free_port()
b = m.Broker(extra=f"listener {port} 127.0.0.1\n{TLS}tls_version tlsv1.2\n").start()
px = m.Proxy(port)
cctx = ssl.create_default_context(cafile=f"{d}/ca.crt")
cctx.maximum_version = ssl.TLSVersion.TLSv1_2
s = cctx.wrap_socket(socket.create_connection(("127.0.0.1", px.port)), server_hostname="localhost")
s.sendall(m.connect("d1", 60))
s.recv(10)
time.sleep(0.2)
crt = (px.bytes("C>B"), px.bytes("B>C"), s.version())
s.close()
px.close()
b.close()
print(f"\n{'TLS 1.2 with':<26} {'client sent':>12} {'broker sent':>12}  (handshake and CONNECT/CONNACK)")
print(f"{'a pre-shared key':<26} {psk[0]:>12} {psk[1]:>12}")
print(f"{'a P-256 server certificate':<26} {crt[0]:>12} {crt[1]:>12}")

section("A revoked certificate")
os.makedirs(f"{d}/ca", exist_ok=True)
open(f"{d}/ca/index.txt", "w").close()
with open(f"{d}/ca/crlnumber", "w") as f:
    f.write("01\n")
with open(f"{d}/ca.cnf", "w") as f:
    f.write(f"[ca]\ndefault_ca=CA_default\n[CA_default]\ndatabase={d}/ca/index.txt\ncrlnumber={d}/ca/crlnumber\ndefault_md=sha256\ndefault_crl_days=30\n")
CA = f"openssl ca -config {d}/ca.cnf -cert {d}/ca.crt -keyfile {d}/ca.key"
sh(f"{CA} -revoke {d}/d1.crt 2>&1 | grep -E 'Revoking|updated'", show="openssl ca -revoke d1.crt")
sh(f"{CA} -gencrl -out {d}/crl.pem 2>&1 | grep -v 'Using configuration'; openssl crl -in {d}/crl.pem -noout -nextupdate -text | grep -E 'Next Update|Serial Number' | sed 's/Serial Number: .*/Serial Number: (the serial of d1)/'", show="openssl ca -gencrl -out crl.pem\n$ openssl crl -in crl.pem -noout -nextupdate -text")
port = m.free_port()
b = m.Broker(extra=f"listener {port} 127.0.0.1\n{TLS}require_certificate true\ncrlfile {d}/crl.pem\n").start()
for who in ("d2", "d1"):
    sh(f"mosquitto_pub -d -p {port} --cafile {d}/ca.crt --cert {d}/{who}.crt --key {d}/{who}.key -i {who} -t dev/{who}/temp -m 1 2>&1 | grep -E 'CONNACK|rror'", show=f"mosquitto_pub -d -p $PORT --cafile ca.crt --cert {who}.crt --key {who}.key \\\n    -i {who} -t dev/{who}/temp -m 1")
print("broker log:")
for l in b.log():
    if "certificate" in l.lower() or "protocol error" in l.lower():
        print("  " + l)
b.close()

section("A list that is past its Next Update")
sh(f"{CA} -gencrl -crlsec 2 -out {d}/crl.pem 2>&1 | grep -v 'Using configuration'", show="openssl ca -gencrl -crlsec 2 -out crl.pem    # a list that lasts 2 s")
time.sleep(4)
port = m.free_port()
b = m.Broker(extra=f"listener {port} 127.0.0.1\n{TLS}require_certificate true\ncrlfile {d}/crl.pem\n").start()
sh(f"mosquitto_pub -d -p {port} --cafile {d}/ca.crt --cert {d}/d2.crt --key {d}/d2.key -i d2 -t dev/d2/temp -m 1 2>&1 | grep -E 'CONNACK|rror'",
   show="mosquitto_pub -d -p $PORT --cafile ca.crt --cert d2.crt --key d2.key \\\n    -i d2 -t dev/d2/temp -m 1    # d2 is not on the list")
b.close()

section("Revoking a device that is connected")
sh(f"{CA} -gencrl -out {d}/crl.pem 2>&1 | grep -v 'Using configuration'", show="openssl ca -gencrl -out crl.pem")
port = m.free_port()
b = m.Broker(extra=f"listener {port} 127.0.0.1\n{TLS}require_certificate true\ncrlfile {d}/crl.pem\n").start()


def device_link():
    ctx = ssl.create_default_context(cafile=f"{d}/ca.crt")
    ctx.load_cert_chain(f"{d}/d2.crt", f"{d}/d2.key")
    s = ctx.wrap_socket(socket.create_connection(("127.0.0.1", port), timeout=3), server_hostname="localhost")
    s.sendall(m.connect("d2", 60))
    return s, m.describe(s.recv(10))


link, answer = device_link()
print("d2 connects: " + answer)
sh(f"{CA} -revoke {d}/d2.crt 2>&1 | grep -E 'Revoking|updated' | sed 's/Certificate .*/Certificate (the serial of d2)./'", show="openssl ca -revoke d2.crt")
sh(f"{CA} -gencrl -out {d}/crl.pem 2>&1 | grep -v 'Using configuration'", show="openssl ca -gencrl -out crl.pem")
print("$ kill -HUP <mosquitto>")
b.proc.send_signal(signal.SIGHUP)
time.sleep(1)


def ping(s):
    try:
        s.sendall(m.pingreq())
        back = s.recv(10)
        return m.describe(back) if back else "the connection is closed"
    except (OSError, ssl.SSLError) as e:
        return f"{type(e).__name__}"


print("the open connection sends a PINGREQ: " + ping(link))
link.close()
time.sleep(0.3)
try:
    again, answer = device_link()
    print("d2 connects again: " + (answer or "no answer"))
    again.close()
except (OSError, ssl.SSLError) as e:
    print("d2 connects again: " + str(getattr(e, "reason", e)))
b.close()

section("A key that never leaves the device")
os.makedirs(f"{d}/dev3", exist_ok=True)
sh(f"openssl ecparam -name prime256v1 -genkey -noout -out {d}/dev3/d3.key", show="openssl ecparam -name prime256v1 -genkey -noout -out d3.key      # on the device")
sh(f"openssl req -new -key {d}/dev3/d3.key -subj /CN=d3 -out {d}/dev3/d3.csr", show="openssl req -new -key d3.key -subj /CN=d3 -out d3.csr               # on the device")
with open(f"{d}/dev3/client.ext", "w") as f:
    f.write("keyUsage=digitalSignature\nextendedKeyUsage=clientAuth\n")
sh(f"openssl x509 -req -in {d}/dev3/d3.csr -CA {d}/ca.crt -CAkey {d}/ca.key -CAcreateserial -sha256 -days 3650 -extfile {d}/dev3/client.ext -out {d}/dev3/d3.crt 2>&1",
   show="openssl x509 -req -in d3.csr -CA ca.crt -CAkey ca.key -CAcreateserial -sha256 \\\n    -days 3650 -extfile client.ext -out d3.crt                        # at the certificate authority")
sh(f"openssl verify -purpose sslclient -CAfile {d}/ca.crt {d}/dev3/d3.crt | sed 's#.*/##'", show="openssl verify -purpose sslclient -CAfile ca.crt d3.crt")
print(f"the request that left the device: {os.path.getsize(f'{d}/dev3/d3.csr')} bytes; it holds the public key and no private key")

print("\nsize of the CRL file, DER, by number of revoked certificates (serial numbers of 20 bytes)")
for n in (1, 100, 1000, 10000):
    with open(f"{d}/ca/index.txt", "w") as f:
        for i in range(n):
            serial = (bytes([0x40]) + os.urandom(19)).hex().upper()
            f.write(f"R\t270101000000Z\t261218000000Z\t{serial}\tunknown\t/CN=dev{i}\n")
    subprocess.run(f"{CA} -gencrl -out {d}/crl{n}.pem", shell=True, capture_output=True)
    size = len(subprocess.run(f"openssl crl -in {d}/crl{n}.pem -outform DER", shell=True, capture_output=True).stdout)
    print(f"  {n:>6} revoked: {size:>7} bytes")
