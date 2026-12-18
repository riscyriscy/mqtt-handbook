"""Chapter 7: when does libmosquitto try to reconnect? A listener that closes every connection records the attempts of d1agent,
which sets mosquitto_reconnect_delay_set(m, 1, 60, true)."""
import os
import socket
import subprocess
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
subprocess.run(["cc", "-O2", "-Wall", "-Wextra", "-o", os.path.join(HERE, "d1agent"), os.path.join(HERE, "d1agent.c"), "-lmosquitto"], check=True)
temp = tempfile.mktemp()
open(temp, "w").write("48300\n")
srv = socket.socket()
srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(("127.0.0.1", 0))
srv.listen(5)
srv.settimeout(0.2)
port = srv.getsockname()[1]
agent = subprocess.Popen([os.path.join(HERE, "d1agent"), "127.0.0.1", str(port), "1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         env=dict(os.environ, D1_TEMP_FILE=temp))
t0 = time.time()
times = []
while time.time() - t0 < 45:
    try:
        c, _ = srv.accept()
        times.append(time.time() - t0)
        c.close()
    except socket.timeout:
        pass
agent.terminate()
agent.wait()
print("attempt  at (s)  since the one before (s)")
for i, t in enumerate(times):
    print(f"{i + 1:5d}  {t:7.1f}  {(t - times[i - 1]) if i else 0:8.1f}")
