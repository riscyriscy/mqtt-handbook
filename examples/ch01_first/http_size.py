"""Chapter 1: the bytes of one reading sent as an HTTP/1.1 POST and as an MQTT QoS 1 PUBLISH, counted at the application level
(what the socket carries above TCP) on an open connection."""
import http.server
import os
import socket
import sys
import threading

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
import mqttlab as m  # noqa: E402

BODY = b'{"t":21.5,"h":48.2,"p":1013.2,"v":3.31,"rssi":-67}'
TOKEN = "a" * 32                                       # a 32 character device token


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    seen = {}

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *a):
        pass



srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
port = srv.server_address[1]

request = (f"POST /api/v1/devices/d1/telemetry HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nContent-Type: application/json\r\n"
           f"Authorization: Bearer {TOKEN}\r\nContent-Length: {len(BODY)}\r\n\r\n").encode() + BODY
s = socket.create_connection(("127.0.0.1", port))
s.sendall(request)
reply = s.recv(4096)
s.sendall(request)                                     # the second request on the same connection: no new handshake
reply2 = s.recv(4096)
s.close()
print("HTTP/1.1, one reading in a POST on an open connection (minimal headers, 32 character bearer token)")
print(f"  request  {len(request)} bytes: {len(request) - len(BODY)} of headers and {len(BODY)} of JSON body")
print(f"  response {len(reply2)} bytes: {reply2.splitlines()[0].decode()}")
print(f"  total    {len(request) + len(reply2)} bytes")

mq_pub = m.publish("dev/d1/telemetry", BODY, qos=1, pid=1)
mq_ack = m.ack(4, 1)
print("MQTT 3.1.1, the same reading in a QoS 1 PUBLISH on an open connection")
print(f"  PUBLISH  {len(mq_pub)} bytes: {len(mq_pub) - len(BODY)} of header and topic and {len(BODY)} of JSON body")
print(f"  PUBACK   {len(mq_ack)} bytes")
print(f"  total    {len(mq_pub) + len(mq_ack)} bytes")
print(f"the HTTP exchange carries {(len(request) + len(reply2)) / (len(mq_pub) + len(mq_ack)):.1f} times the bytes of the MQTT exchange")
