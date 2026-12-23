"""Chapter 6: two failures of the first version of the d1 client, and the same two runs with the corrected client.
A. A command is queued for the persistent session while the client is away. The broker sends it right after CONNACK,
   in front of the SUBACK that the client waits for.
B. Twenty-five QoS 1 commands of 300 bytes, larger than the 256 byte buffer and more than the broker's window of 20."""
import os
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
import mqttlab as m  # noqa: E402


def start(exe, port, rows, t0):
    p = subprocess.Popen([os.path.join(HERE, exe), str(port)], stdout=subprocess.PIPE, text=True, bufsize=1)
    threading.Thread(target=lambda: [rows.append((time.time() - t0, l.rstrip())) for l in p.stdout], daemon=True).start()
    return p


def pub(port, payload):
    subprocess.run(["mosquitto_pub", "-p", str(port), "-q", "1", "-t", "dev/d1/cmd", "-m", payload])


def stop(p):
    p.terminate()
    p.wait()


def show(rows, skip="telemetry"):
    for t, l in rows:
        if skip not in l:
            print(f"  {t:5.1f} s  {l}")


def scenario_a(exe):
    rows = []
    with m.Broker() as b:
        t0 = time.time()
        d1 = start(exe, b.port, rows, t0)
        time.sleep(1.5)
        stop(d1)
        rows.append((time.time() - t0, "-- client stopped, command queued while it is away --"))
        pub(b.port, "led=on")
        rows.append((time.time() - t0, "-- client started again --"))
        d1 = start(exe, b.port, rows, t0)
        time.sleep(5)
        stop(d1)
    show(rows)


def scenario_b(exe):
    rows = []
    with m.Broker() as b:
        t0 = time.time()
        d1 = start(exe, b.port, rows, t0)
        time.sleep(1.5)
        rows.append((time.time() - t0, "-- publish 25 commands of 300 bytes at QoS 1 --"))
        for _ in range(25):
            pub(b.port, "x" * 300)
        time.sleep(3)
        rows.append((time.time() - t0, "-- publish led=off --"))
        pub(b.port, "led=off")
        time.sleep(3)
        stop(d1)
    show(rows)


for exe in ("d1_naive", "d1_fast"):
    print(f"== {exe}: A, a command waits for the client in the persistent session")
    scenario_a(exe)
    print(f"\n== {exe}: B, 25 commands of 300 bytes")
    scenario_b(exe)
    print()
