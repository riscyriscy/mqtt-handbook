"""Chapter 12: four ways to deliver a command to a device that is offline when the command is sent, and what the device
executes each time it comes back. The device is a loop of: connect, subscribe, run every command it is given, disconnect."""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

V5 = 5


def device_visit(port, clean, ver=4, props=b"", dedupe=None, sub_qos=1):
    """One connection of the device. Returns the list of command payloads it received."""
    c = m.RawClient(port)
    c.send(m.connect("d1", 60, clean, version=ver, props=props))
    c.recv_packet()
    c.send(m.subscribe(1, [("dev/d1/cmd", sub_qos)], ver))
    got = []
    while True:
        p = c.recv_packet(0.5)
        if not p:
            break
        if p[0] >> 4 != 3:                            # a SUBACK, not a command
            continue
        _, i = m.read_varint(p, 1)
        tl = int.from_bytes(p[i:i + 2], "big")
        j = i + 2 + tl
        qos = (p[0] >> 1) & 3
        pid = None
        if qos:
            pid = int.from_bytes(p[j:j + 2], "big")
            j += 2
        if ver == 5:
            _, j = m.decode_props(p, j)
        payload = p[j:]
        got.append(payload.decode())
        if pid is not None:
            c.send(m.ack(4, pid, ver))
    c.send(m.disconnect(ver))
    c.close()
    return got


def operator(port, payload, qos=1, retain=False, ver=4, props=b""):
    c = m.RawClient(port)
    c.send(m.connect("ops", 60, True, version=ver))
    c.recv_packet()
    c.send(m.publish("dev/d1/cmd", payload, qos=qos, retain=retain, pid=1 if qos else 0, version=ver, props=props))
    if qos:
        c.recv_packet()
    c.send(m.disconnect(ver))
    c.close()


def scenario(title, setup):
    with m.Broker() as b:
        print(f"\n{title}")
        setup(b)


def a(b):
    device_visit(b.port, False)                       # the device registers a persistent session, then goes away
    operator(b.port, b"reboot", qos=1, retain=False)
    time.sleep(0.2)
    for n in (1, 2, 3):
        print(f"  visit {n}: {device_visit(b.port, False)}")


def r(b):
    operator(b.port, b"reboot", qos=1, retain=True)
    for n in (1, 2, 3):
        print(f"  visit {n}: {device_visit(b.port, True)}")


def e(b):
    device_visit(b.port, False, 5, m.prop_u32(0x11, 60))
    operator(b.port, b"reboot", qos=1, ver=5, props=m.prop_u32(0x02, 2))
    time.sleep(3)
    print(f"  visit 1 after 3 s: {device_visit(b.port, False, 5, m.prop_u32(0x11, 60))}")


def q0(b):
    operator(b.port, b"reboot", qos=0, retain=False)
    time.sleep(0.2)
    print(f"  visit 1: {device_visit(b.port, True)}")


print("A command is sent while the device is away. Then the device connects three times.")
scenario("1. QoS 1, not retained, persistent session (clean session off)", a)
scenario("2. QoS 1, retained, device connects with a clean session each time", r)
scenario("3. QoS 1, not retained, persistent session, Message Expiry Interval 2 s, device returns after 3 s (MQTT 5)", e)
scenario("4. QoS 0, not retained", q0)

print("\nA command that carries an identifier, executed at most once")
seen = set()
executed = []


def execute(payload):
    cid = payload.split(":", 1)[0]
    if cid in seen:
        return "ignored (already done)"
    seen.add(cid)
    executed.append(payload)
    return "executed"


with m.Broker() as b:
    # the retained copy of command 41 is delivered at every visit; the identifier makes the repeats harmless
    operator(b.port, b"41:reboot", qos=1, retain=True)
    for n in (1, 2, 3):
        for cmd in device_visit(b.port, True):
            print(f"  visit {n}: {cmd!r} {execute(cmd)}")
print(f"  executed in total: {executed}")
