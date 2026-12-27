"""Chapter 11: the connection manager of Table 11.1, tested without a network and then run against brokers."""
import glob
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
CH06 = os.path.join(HERE, "..", "ch06_paho")
PAHO = os.environ.get("PAHO", os.path.join(HERE, "..", "..", "third_party", "paho.mqtt.embedded-c", "MQTTPacket", "src"))
OUT = tempfile.mkdtemp(prefix="connmgr-")
CC = ["cc", "-Wall", "-Wextra", "-Wno-unused-parameter", "-I", HERE, "-I", CH06, "-I", PAHO]


def build(name, sources, extra):
    exe = os.path.join(OUT, name)
    subprocess.run(CC + extra + ["-o", exe] + sources, check=True)
    return exe


test = build("test_connmgr", [os.path.join(HERE, f) for f in ("test_connmgr.c", "connmgr.c")],
             ["-g", "-fsanitize=address,undefined", "-fno-sanitize-recover"])
paho = [f for f in glob.glob(os.path.join(PAHO, "MQTT*.c")) if "Server" not in f and "Format" not in f]
d1 = build("connmgr_d1", [os.path.join(HERE, "connmgr_d1.c"), os.path.join(HERE, "connmgr.c"),
                          os.path.join(CH06, "d1_client.c")] + paho, ["-O2", "-DKEEPALIVE_S=4", "-DTELEMETRY_MS=1000"])

print("== every transition, with a fake link and a clock that the test sets", flush=True)
subprocess.run([test], check=True)


def run(port, seconds, during=None):
    """Run the client for a time, printing its lines with the time they arrived."""
    t0 = time.monotonic()
    p = subprocess.Popen([d1, str(port)], stdout=subprocess.PIPE, text=True)

    def read():
        for line in p.stdout:
            print(f"  {time.monotonic() - t0:5.1f} s  {line.rstrip()}", flush=True)

    r = threading.Thread(target=read)
    r.start()
    if during:
        during(t0)
    time.sleep(max(0.0, seconds - (time.monotonic() - t0)))
    p.kill()
    p.wait()
    r.join()


def fake_broker(connack_code):
    """A broker that answers CONNECT, SUBSCRIBE and PINGREQ, and never acknowledges a PUBLISH."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(4)

    def serve(c):
        buf = b""
        while True:
            try:
                data = c.recv(4096)
            except OSError:
                return
            if not data:
                return
            buf += data
            while len(buf) >= 2 and len(buf) >= 2 + buf[1]:          # every packet here is under 128 bytes
                kind, buf = buf[0] >> 4, buf[2 + buf[1]:]
                if kind == 1:
                    c.sendall(bytes([0x20, 2, 0, connack_code]))
                    if connack_code:
                        c.close()
                        return
                elif kind == 8:
                    c.sendall(bytes([0x90, 3, 0, 1, 1]))
                elif kind == 12:
                    c.sendall(bytes([0xD0, 0]))

    def accept():
        while True:
            c, _ = srv.accept()
            threading.Thread(target=serve, args=(c,), daemon=True).start()

    threading.Thread(target=accept, daemon=True).start()
    return srv.getsockname()[1]


print("\n== Mosquitto is killed 2 s after the start and started again at 8 s", flush=True)
b = m.Broker().start()


def outage(t0):
    time.sleep(2 - (time.monotonic() - t0))
    b.kill9()
    print(f"  {time.monotonic() - t0:5.1f} s  (broker killed)", flush=True)
    time.sleep(8 - (time.monotonic() - t0))
    b.start()
    print(f"  {time.monotonic() - t0:5.1f} s  (broker started)", flush=True)


run(b.port, 20, outage)
b.close()

print("\n== A broker that never sends the PUBACK of the announcement", flush=True)
run(fake_broker(0), 9)

print("\n== A broker that refuses the CONNECT with return code 5", flush=True)
run(fake_broker(5), 9)
