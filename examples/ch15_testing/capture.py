"""Chapter 15: capture the traffic of the d1 client with tcpdump and read it back as MQTT packets."""
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
import mqttlab as m  # noqa: E402
import mqttpcap  # noqa: E402

PAHO = os.environ.get("PAHO", os.path.join(HERE, "..", "..", "third_party", "paho.mqtt.embedded-c", "MQTTPacket", "src"))
d1 = os.path.join(HERE, "..", "ch06_paho")
exe = os.path.join(tempfile.mkdtemp(), "d1_fast")
srcs = [os.path.join(d1, "d1_client.c"), os.path.join(d1, "d1_posix.c")] + [
    os.path.join(PAHO, f) for f in ("MQTTPacket.c", "MQTTConnectClient.c", "MQTTSerializePublish.c", "MQTTDeserializePublish.c",
                                    "MQTTSubscribeClient.c", "MQTTUnsubscribeClient.c")]
subprocess.run(["cc", "-O2", "-Wno-unused-parameter", "-DKEEPALIVE_S=4", "-DTELEMETRY_MS=1000", f"-I{PAHO}", f"-I{d1}", "-o", exe] + srcs, check=True)

with m.Broker() as b:
    pcap = os.path.join(b.dir, "d1.pcap")
    cmd = ["tcpdump", "-i", "lo", "--immediate-mode", "-n", "-U", "-w", pcap, "tcp", "port", str(b.port)]
    print("$ " + " ".join(cmd).replace(pcap, "d1.pcap").replace(str(b.port), "$PORT"))
    cap = subprocess.Popen(cmd, stderr=subprocess.DEVNULL)
    time.sleep(0.7)
    client = subprocess.Popen([exe, str(b.port)], stdout=subprocess.DEVNULL)
    time.sleep(2.6)
    subprocess.run(["mosquitto_pub", "-p", str(b.port), "-q", "1", "-t", "dev/d1/cmd", "-m", "led=on"])
    time.sleep(2.5)
    client.terminate()
    client.wait()
    time.sleep(0.3)
    cap.terminate()
    cap.wait()
    print("$ python3 tools/mqttpcap.py d1.pcap $PORT 4")
    for t, d, pkt in mqttpcap.mqtt_packets(pcap, b.port, 4):
        print(f"{t:7.3f} s  {d}  {m.describe(pkt, 4)}")
