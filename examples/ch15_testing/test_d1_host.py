"""Tests of the d1 client (Paho MQTTPacket, host build) against a real Mosquitto broker. Each test starts its own broker on a
free port, so the tests are independent and can run in any order."""
import subprocess
import time


def test_announces_online(broker, sub, d1):
    status = sub("dev/d1/status")
    d1(broker.port)
    assert status.lines(1) == ["dev/d1/status online"]


def test_telemetry_arrives_once_a_second(broker, sub, d1):
    t = sub("dev/d1/telemetry")
    d1(broker.port)
    lines = t.lines(3)
    assert [l.split(" ", 1)[1] for l in lines] == ['{"t":21.0}', '{"t":21.1}', '{"t":21.2}']


def test_command_reaches_the_client(broker, d1):
    c = d1(broker.port)
    assert c.wait_for("connected")
    time.sleep(0.3)
    subprocess.run(["mosquitto_pub", "-p", str(broker.port), "-q", "1", "-t", "dev/d1/cmd", "-m", "led=on"], check=True)
    assert c.wait_for("cmd led=on")


def test_will_is_retained_after_kill(broker, sub, d1):
    status = sub("dev/d1/status")
    c = d1(broker.port)
    assert status.lines(1) == ["dev/d1/status online"]
    c.kill9()
    assert status.lines(1) == ["dev/d1/status offline"]
    late = sub("dev/d1/status")                       # a subscriber that arrives afterwards sees the retained will
    assert late.lines(1) == ["dev/d1/status offline"]


def test_reconnects_after_broker_restart(broker, d1):
    c = d1(broker.port)
    assert c.wait_for("connected")
    broker.kill9()
    assert c.wait_for("link lost")
    broker.start()
    assert c.wait_for("connected", timeout=10)


def test_refused_connection_is_retried(d1):
    import mqttlab as m
    b = m.Broker(extra="password_file {dir}/pw\nallow_anonymous false\n", name="auth")
    b.write("pw", "")                                  # a password file with no users: every anonymous client is refused
    b.start()
    try:
        c = d1(b.port)
        assert c.wait_for("connect failed")
        assert c.wait_for("connect failed")            # and it tries again
    finally:
        b.stop()


def test_command_waiting_in_the_session_does_not_block_the_start(broker, d1):
    c = d1(broker.port)
    assert c.wait_for("connected")
    c.kill9()                                          # the session stays at the broker
    subprocess.run(["mosquitto_pub", "-p", str(broker.port), "-q", "1", "-t", "dev/d1/cmd", "-m", "led=on"], check=True)
    c = d1(broker.port)                                # the broker sends the command between CONNACK and SUBACK
    assert c.wait_for_all("cmd led=on", "connected")   # either line can be printed first


def test_oversize_command_is_dropped_and_the_link_stays(broker, d1):
    c = d1(broker.port)
    assert c.wait_for("connected")
    time.sleep(0.3)
    subprocess.run(["mosquitto_pub", "-p", str(broker.port), "-q", "1", "-t", "dev/d1/cmd", "-m", "x" * 300], check=True)
    time.sleep(0.5)
    subprocess.run(["mosquitto_pub", "-p", str(broker.port), "-q", "1", "-t", "dev/d1/cmd", "-m", "led=off"], check=True)
    assert c.wait_for("cmd led=off")
