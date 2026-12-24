"""Chapter 9: the ESP-MQTT d1 client on the ESP-IDF linux target with TLS. The broker has a plain listener for the
watcher and a TLS listener on 127.0.0.1:18883 that asks for a client certificate."""
import os
import re
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(HERE, "..", "..", "tools")
sys.path.insert(0, TOOLS)
import mqttlab as m  # noqa: E402

ESP_MQTT = os.environ.get("ESP_MQTT", os.path.join(HERE, "..", "..", "third_party", "esp-mqtt"))
OUT = os.environ.get("ESP_TLS_BUILD", os.path.join(HERE, "out_esp_tls"))
os.makedirs(OUT, exist_ok=True)
certs = tempfile.mkdtemp(prefix="certs-")
other = tempfile.mkdtemp(prefix="other-ca-")
for d in (certs, other):
    subprocess.run(["bash", os.path.join(TOOLS, "certs.sh"), d, "d1"], check=True)
print("$ build_esp.sh ESP_MQTT_DIR BUILD_DIR CERT_DIR", flush=True)
subprocess.run(["sh", os.path.join(HERE, "build_esp.sh"), ESP_MQTT, OUT, certs], check=True)


def broker(server_dir):
    """The server certificate and key come from server_dir; client certificates are checked against certs."""
    tls = (f"listener 18883 127.0.0.1\ncafile {certs}/ca.crt\ncertfile {server_dir}/server.crt\n"
           f"keyfile {server_dir}/server.key\nrequire_certificate true\nuse_identity_as_username true\n")
    return m.Broker(extra=tls).start()


def client():
    p = subprocess.Popen(["stdbuf", "-oL", os.path.join(OUT, "d1_esp.elf")], stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, bufsize=1)
    lines = []

    def read():
        for raw in p.stdout:
            lines.append((time.time() - t0, re.sub(r"\x1b\[[0-9;]*m", "", raw).rstrip()))

    threading.Thread(target=read, daemon=True).start()
    return p, lines


def show(lines, words=()):
    """The lines the program prints, and the lines of the ESP-IDF log that hold one of words."""
    for ts, l in lines:
        esp_log = re.match(r"[IWEDV] \(\d+\) (.*)", l)
        if l and (not esp_log or any(w in l for w in words)):
            print(f"  {ts:5.1f} s  esp   : {esp_log.group(1) if esp_log else l}")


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
w.close(); app.kill(); app.wait(); b.close()

print("\n== A broker whose certificate another CA signed")
b = broker(other)
t0 = time.time()
app, lines = client()
time.sleep(1.0)
show(lines, words=("esp-tls", "transport_base", "mqtt_client"))
log(b, "OpenSSL Error")
app.kill(); app.wait(); b.close()
