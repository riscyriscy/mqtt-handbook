"""Fixtures for the d1 tests: a scratch Mosquitto broker per test and the host build of the Paho d1 client."""
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
import mqttlab as m  # noqa: E402

PAHO = os.environ.get("PAHO", os.path.join(HERE, "..", "..", "third_party", "paho.mqtt.embedded-c", "MQTTPacket", "src"))


@pytest.fixture(scope="session")
def d1_binary(tmp_path_factory):
    out = tmp_path_factory.mktemp("d1")
    d1 = os.path.join(HERE, "..", "ch06_paho")
    src = [os.path.join(d1, os.environ.get("D1_SOURCE", "d1_client.c")), os.path.join(d1, "d1_posix.c")] + [
        os.path.join(PAHO, f) for f in ("MQTTPacket.c", "MQTTConnectClient.c", "MQTTSerializePublish.c",
                                        "MQTTDeserializePublish.c", "MQTTSubscribeClient.c", "MQTTUnsubscribeClient.c")]
    exe = str(out / "d1_fast")
    subprocess.run(["cc", "-O2", "-Wno-unused-parameter", "-DKEEPALIVE_S=4", "-DTELEMETRY_MS=1000", f"-I{PAHO}", f"-I{d1}", "-o", exe] + src,
                   check=True)
    return exe


@pytest.fixture
def broker():
    with m.Broker() as b:
        yield b


class Lines:
    """Lines read from a process's output with os.read and a buffer of our own. select() on the pipe cannot see lines that
    a buffered readline() has already pulled in, so two lines that arrive together would leave the second one unseen."""

    def __init__(self, proc):
        self.proc, self.buf, self.eof = proc, b"", False

    def next(self, until):
        """The next line, or None when time runs out or the process closed its output."""
        import os
        import select
        import time
        while b"\n" not in self.buf:
            left = until - time.time()
            if left <= 0 or self.eof:
                return None
            r, _, _ = select.select([self.proc.stdout], [], [], min(left, 0.2))
            if r:
                data = os.read(self.proc.stdout.fileno(), 4096)
                if not data:
                    self.eof = True
                    return None
                self.buf += data
        line, self.buf = self.buf.split(b"\n", 1)
        return line.decode()


class Sub:
    """mosquitto_sub on a topic filter; lines() waits for COUNT lines or TIMEOUT seconds."""

    def __init__(self, port, topic):
        self.p = subprocess.Popen(["mosquitto_sub", "-p", str(port), "-t", topic, "-F", "%t %p", "-q", "1"],
                                  stdout=subprocess.PIPE)
        self.reader = Lines(self.p)

    def lines(self, count, timeout=6):
        import time
        out, end = [], time.time() + timeout
        while len(out) < count:
            line = self.reader.next(end)
            if line is None:
                break
            out.append(line)
        return out

    def close(self):
        self.p.terminate()
        self.p.wait()


@pytest.fixture
def sub(broker):
    made = []

    def make(topic):
        s = Sub(broker.port, topic)
        made.append(s)
        import time
        time.sleep(0.3)
        return s
    yield make
    for s in made:
        s.close()


class Client:
    """The d1 binary as a process; wait_for(text) reads its output lines until one contains text."""

    def __init__(self, exe, port):
        self.p = subprocess.Popen([exe, str(port)], stdout=subprocess.PIPE)
        self.reader = Lines(self.p)

    def wait_for(self, text, timeout=8):
        return self.wait_for_all(text, timeout=timeout)

    def wait_for_all(self, *texts, timeout=8):
        """True when every text has appeared in the output, in any order."""
        import time
        left, end = list(texts), time.time() + timeout
        while left:
            line = self.reader.next(end)
            if line is None:
                return False
            left = [t for t in left if t not in line]
        return True

    def kill9(self):
        self.p.kill()
        self.p.wait()

    def stop(self):
        if self.p.poll() is None:
            self.p.terminate()


@pytest.fixture
def d1(d1_binary):
    made = []

    def start(port):
        c = Client(d1_binary, port)
        made.append(c)
        return c
    yield start
    for c in made:
        c.stop()
