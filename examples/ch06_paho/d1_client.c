/* d1_client.c: MQTT 3.1.1 on Paho MQTTPacket. One buffer, no malloc, no threads. */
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

static uint8_t  buf[BUFSZ];                      /* one buffer for TX and RX */
static uint32_t last_tx, last_rx, last_ping, last_telemetry;

static int rx_ok;                                /* cleared by any short read */
unsigned mqtt_dropped;                           /* packets too large for buf, since start */

static int get_bytes(unsigned char *p, int n)
{
    int r = net_recv(p, n);
    if (r != n) rx_ok = 0;
    return r;
}

static int tx(int len)
{
    if (len <= 0 || net_send(buf, len) != len) return -1;
    last_tx = now_ms();
    return 0;
}

/* Read a packet that does not fit in buf to its end and throw it away. A QoS 1 PUBLISH is still acknowledged, as the
 * specification requires. Without the PUBACK it keeps a place in the broker's window, and a full window stops every
 * later command. */
static int drop_packet(int header, int rem)
{
    int pos = 0, topic_len = 0;
    unsigned short id = 0;
    while (pos < rem) {
        int n = rem - pos < (int)sizeof buf ? rem - pos : (int)sizeof buf;
        if (get_bytes(buf, n) != n) return -1;
        for (int i = 0; i < n; i++, pos++) {                 /* the identifier follows the topic */
            if (pos < 2) topic_len = topic_len << 8 | buf[i];
            else if (pos == 2 + topic_len) id = (unsigned short)(buf[i] << 8);
            else if (pos == 3 + topic_len) id |= buf[i];
        }
    }
    mqtt_dropped++;
    if (header >> 4 == PUBLISH && (header >> 1 & 3) == 1 && rem >= 4 + topic_len)
        return tx(MQTTSerialize_ack(buf, sizeof buf, PUBACK, 0, id));
    return 0;
}

/* Read one packet into buf and return its type, 0 for a packet that did not fit (it is dropped), or -1 when the link
 * failed. MQTTPacket_read is not used: it ignores a failed read of the length field and returns the type anyway, and it
 * leaves the body of an oversize packet in the stream, so that the next read starts in the middle of it. */
static int read_packet(void)
{
    int rem = 0, len = 1;
    rx_ok = 1;
    if (get_bytes(buf, 1) != 1) return -1;
    int header = buf[0];
    MQTTPacket_decode(get_bytes, &rem);
    if (!rx_ok) return -1;
    len += MQTTPacket_encode(buf + 1, rem);
    if (len + rem > (int)sizeof buf) return drop_packet(header, rem);
    if (rem && get_bytes(buf + len, rem) != rem) return -1;
    return buf[0] >> 4;
}

/* A PUBLISH from the broker: hand the payload to the application, then acknowledge it. Other packets need no action. */
static int handle(int type)
{
    if (type == PUBLISH) {
        unsigned char dup, retained; unsigned short id; int qos, plen;
        MQTTString topic; unsigned char *pl;
        if (MQTTDeserialize_publish(&dup, &qos, &retained, &id, &topic, &pl, &plen, buf, sizeof buf) != 1 || plen < 0) return -1;   /* plen < 0: no room for the packet id */
        on_command((const char *)pl, plen);      /* consume before the ack reuses buf */
        if (qos == 1 && tx(MQTTSerialize_ack(buf, sizeof buf, PUBACK, 0, id))) return -1;
    }
    return 0;
}

/* Wait for the packet that answers a request. A persistent session can deliver queued commands first, so other
 * packets are handled while waiting. */
static int wait_for(int expect)
{
    for (int i = 0; i < 32; i++) {
        int type = read_packet();
        if (type < 0) return -1;
        if (type == expect) return 0;
        if (handle(type) < 0) return -1;
    }
    return -1;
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
    unsigned short sub_id; int count = 0, granted[2];          /* 2: the library can write maxcount + 1 values */
    if (MQTTDeserialize_suback(&sub_id, 1, &count, granted, buf, sizeof buf) != 1 || count < 1 || (granted[0] & 0x80))
        return -1;                                             /* 0x80: the broker refused the subscription */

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
    /* A PINGREQ goes out after half a keepalive with nothing sent, so that the broker keeps the connection, or with
     * nothing received, so that a dead link shows. Silence from the broker for a whole keepalive ends the link. */
    now = now_ms();                                            /* the telemetry send moved last_tx */
    uint32_t half = (KEEPALIVE_S * 1000u) / 2;
    if ((now - last_tx >= half || now - last_rx >= half) && now - last_ping >= half) {
        if (tx(MQTTSerialize_pingreq(buf, sizeof buf))) return -1;
        last_ping = now;
    }
    if (now - last_rx >= KEEPALIVE_S * 1000u) return -1;

    if (!net_readable()) return 0;           /* the read blocks: call it only when data waits */
    int type = read_packet();
    if (type < 0) return -1;
    last_rx = now_ms();
    return handle(type);
}
