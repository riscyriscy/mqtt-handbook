/* d1_client_naive.c: the first version of the d1 client, kept to show two failures that Chapter 6 reproduces. It waits for exactly the packet it expects, and a packet larger than the buffer is a read failure. d1_client.c is the corrected version. */
#include <string.h>
#include "MQTTPacket.h"
#include "d1_client.h"

#ifndef KEEPALIVE_S
#define KEEPALIVE_S   60
#endif
#ifndef TELEMETRY_MS
#define TELEMETRY_MS  10000
#endif
#define BUFSZ         256

unsigned mqtt_dropped;                          /* unused: this version keeps no count */
static uint8_t  buf[BUFSZ];                      /* one buffer for TX and RX */
static uint32_t last_tx, last_rx, last_ping, last_telemetry;

static int rx_ok;                                /* cleared by any short read */

static int get_bytes(unsigned char *p, int n)
{
    int r = net_recv(p, n);
    if (r != n) rx_ok = 0;
    return r;
}

/* MQTTPacket_read ignores a failed read of the length field and still returns the packet type, so the result is trusted
 * only when every read succeeded. */
static int read_packet(void)
{
    rx_ok = 1;
    int type = MQTTPacket_read(buf, sizeof buf, get_bytes);
    return rx_ok ? type : -1;
}

static int tx(int len)
{
    if (len <= 0 || net_send(buf, len) != len) return -1;
    last_tx = now_ms();
    return 0;
}

static int wait_for(int expect)
{
    return read_packet() == expect ? 0 : -1;
}

int mqtt_start(void)
{
    MQTTPacket_connectData d = MQTTPacket_connectData_initializer;
    d.MQTTVersion = 4;                       /* 4 = v3.1.1 */
    d.clientID.cstring = "d1";
    d.keepAliveInterval = KEEPALIVE_S;
    d.cleansession = 0;                      /* persistent session */
    d.willFlag = 1;
    d.will.topicName.cstring = "dev/d1/status";
    d.will.message.cstring = "offline";
    d.will.qos = 1;
    d.will.retained = 1;

    if (tx(MQTTSerialize_connect(buf, sizeof buf, &d))) return -1;
    if (wait_for(CONNACK)) return -1;
    unsigned char session_present, rc;
    if (MQTTDeserialize_connack(&session_present, &rc, buf, sizeof buf) != 1 || rc) return -1;

    MQTTString filter = MQTTString_initializer;
    filter.cstring = "dev/d1/cmd";
    int qos = 1;
    if (tx(MQTTSerialize_subscribe(buf, sizeof buf, 0, 1, 1, &filter, &qos))) return -1;
    if (wait_for(SUBACK)) return -1;

    MQTTString status = MQTTString_initializer;
    status.cstring = "dev/d1/status";
    if (tx(MQTTSerialize_publish(buf, sizeof buf, 0, 1, 1, 2, status, (unsigned char *)"online", 6))) return -1;
    last_rx = last_ping = last_telemetry = now_ms();
    return 0;
}

/* Call from the main loop; a negative return means reconnect. */
int mqtt_poll(void)
{
    uint32_t now = now_ms();

    if (now - last_telemetry >= TELEMETRY_MS) {
        char pl[32];
        int n = read_sensor(pl, sizeof pl);
        MQTTString t = MQTTString_initializer;
        t.cstring = "dev/d1/telemetry";
        if (tx(MQTTSerialize_publish(buf, sizeof buf, 0, 0, 0, 0, t, (unsigned char *)pl, n))) return -1;
        last_telemetry = now;
    }
    /* Silence from the broker for half a keepalive earns a PINGREQ; silence for a whole keepalive ends the link. */
    if (now - last_rx >= (KEEPALIVE_S * 1000u) / 2 && now - last_ping >= (KEEPALIVE_S * 1000u) / 2) {
        if (tx(MQTTSerialize_pingreq(buf, sizeof buf))) return -1;
        last_ping = now;
    }
    if (now - last_rx >= KEEPALIVE_S * 1000u) return -1;

    if (!net_readable()) return 0;           /* MQTTPacket_read blocks: call it only when data waits */
    int type = read_packet();
    if (type < 0) return -1;
    last_rx = now;
    if (type == PUBLISH) {
        unsigned char dup, retained; unsigned short id; int qos, plen;
        MQTTString topic; unsigned char *pl;
        if (MQTTDeserialize_publish(&dup, &qos, &retained, &id, &topic, &pl, &plen, buf, sizeof buf) != 1 || plen < 0) return -1;   /* plen < 0: no room for the packet id */
        on_command((const char *)pl, plen);      /* consume before the ack reuses buf */
        if (qos == 1 && tx(MQTTSerialize_ack(buf, sizeof buf, PUBACK, 0, id))) return -1;
    }                                        /* SUBACK, PUBACK: ignored here */
    return 0;
}
