"""Chapter 9: the Zephyr d1 client on native_sim with TLS. The broker has a plain listener for the watcher and a TLS
listener on 127.0.0.1:18883 that asks for a client certificate."""
import os
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(HERE, "..", "..", "tools")
sys.path.insert(0, TOOLS)
import mqttlab as m  # noqa: E402

ZEPHYR = os.environ.get("ZEPHYR_BASE", os.path.join(HERE, "..", "..", "third_party", "zephyr"))
OUT = os.environ.get("ZEPHYR_TLS_BUILD", os.path.join(HERE, "out_zephyr_tls"))
certs = tempfile.mkdtemp(prefix="certs-")
other = tempfile.mkdtemp(prefix="other-ca-")
for d in (certs, other):
    subprocess.run(["bash", os.path.join(TOOLS, "certs.sh"), d, "d1"], check=True)
print("$ build_zephyr.sh ZEPHYR_DIR OUT_DIR CERT_DIR", flush=True)
subprocess.run(["sh", os.path.join(HERE, "build_zephyr.sh"), ZEPHYR, OUT, certs], check=True, stdout=subprocess.DEVNULL)


def broker(server_dir):
    """The server certificate and key come from server_dir; client certificates are checked against certs."""
    tls = (f"listener 18883 127.0.0.1\ncafile {certs}/ca.crt\ncertfile {server_dir}/server.crt\n"
           f"keyfile {server_dir}/server.key\nrequire_certificate true\nuse_identity_as_username true\n")
    return m.Broker(extra=tls).start()


def client():
    p = subprocess.Popen([os.path.join(OUT, "zephyr", "zephyr.exe"), "-rt", "-no-color"], stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, bufsize=1)
    lines = []
    threading.Thread(target=lambda: [lines.append((time.time() - t0, l.rstrip())) for l in p.stdout], daemon=True).start()
    return p, lines


def show(lines):
    for ts, l in lines:
        if l and not l.startswith(("***", "[")):
            print(f"  {ts:5.1f} s  zephyr: {l}")


def log(b, *words):
    for l in b.log():
        if any(w in l for w in words):
            print("  broker: " + l.strip())


print("\n== TLS with a client certificate")
b = broker(certs)
t0 = time.time()
w = m.Watcher(b.port, ["dev/d1/#"], t0)
app, lines = client()
time.sleep(3.5)
show(lines)
seen = [l for _, l in w.rows if "telemetry" in l]
print(f"  watch : {len(seen)} readings received")
log(b, "as d1 ")
w.close(); app.terminate(); app.wait(); b.close()

print("\n== A broker whose certificate another CA signed")
b = broker(other)
t0 = time.time()
app, lines = client()
time.sleep(2.5)
show(lines)
log(b, "OpenSSL Error")
app.terminate(); app.wait(); b.close()
