/* main.c: the d1 client on Zephyr's MQTT library, MQTT 5, one thread owns the socket.
 * Built for native_sim with host sockets (overlay-nsos.conf); the broker is on 127.0.0.1:D1_BROKER_PORT. */
#ifndef D1_BROKER_PORT
#define D1_BROKER_PORT 18883
#endif
#include <zephyr/kernel.h>
#include <zephyr/net/mqtt.h>
#include <zephyr/net/socket.h>
#include <stdio.h>
#include <string.h>

static uint8_t rx_buf[512], tx_buf[512];
static struct mqtt_client client;
static struct sockaddr_in broker;                  /* the broker address, filled in by main() */
static volatile bool connected;
K_MSGQ_DEFINE(readings, 48, 8, 1);                /* sensor threads: k_msgq_put(&readings, text, K_NO_WAIT) */

static struct mqtt_utf8  will_msg   = MQTT_UTF8_LITERAL("offline");
static struct mqtt_topic will_topic = { .topic = MQTT_UTF8_LITERAL("dev/d1/status"),
                                        .qos = MQTT_QOS_1_AT_LEAST_ONCE };
static struct mqtt_topic cmd_topic  = { .topic = MQTT_UTF8_LITERAL("dev/d1/cmd"),
                                        .qos = MQTT_QOS_1_AT_LEAST_ONCE,
                                        .no_local = 1,
                                        .retain_handling = MQTT_RH_2_DO_NOT_SEND };  /* never run a stored command */
static struct mqtt_subscription_list cmd_sub = { .list = &cmd_topic, .list_count = 1,
                                                 .message_id = 1 };

#ifdef CONFIG_MQTT_LIB_TLS
void d1_tls_setup(struct mqtt_client *client);
#endif

static int publish(const uint8_t *topic, uint32_t tlen, const void *data, uint32_t len,
                   bool retain, const struct mqtt_binstr *corr, bool telemetry)
{
    static uint16_t id = 1;              /* the SUBSCRIBE uses 1 */
    struct mqtt_publish_param p = {0};            /* zero it: the prop block has presence flags */

    p.message.topic.topic.utf8 = topic;
    p.message.topic.topic.size = tlen;
    p.message.topic.qos        = MQTT_QOS_1_AT_LEAST_ONCE;
    p.message.payload.data     = (uint8_t *)data;
    p.message.payload.len      = len;
    p.message_id  = ++id ? id : ++id;             /* never 0 */
    p.retain_flag = retain;
    if (telemetry) {
        p.prop.payload_format_indicator = 1;
        p.prop.content_type             = (struct mqtt_utf8)MQTT_UTF8_LITERAL("application/json");
        p.prop.message_expiry_interval  = 60;     /* stale readings die at the broker */
    }
    if (corr != NULL) {
        p.prop.correlation_data = *corr;
    }
    return mqtt_publish(&client, &p);
}

static void on_mqtt(struct mqtt_client *c, const struct mqtt_evt *evt)
{
    switch (evt->type) {
    case MQTT_EVT_CONNACK:
        if (evt->result != 0) { break; }
        connected = true;
        printk("connected\n");
        mqtt_subscribe(c, &cmd_sub);
        publish((const uint8_t *)"dev/d1/status", 13, "online", 6, true, NULL, false);
        break;
    case MQTT_EVT_SUBACK: {
        const struct mqtt_binstr *rc = &evt->param.suback.return_codes;
        for (uint32_t i = 0; i < rc->len; i++) {
            if (rc->data[i] >= 0x80) { printk("SUBSCRIBE refused: 0x%02x\n", rc->data[i]); }
        }
        break; }
    case MQTT_EVT_PUBLISH: {
        const struct mqtt_publish_param *p = &evt->param.publish;
        uint8_t body[64], scratch[32], corr[32];
        char rtopic[48];
        uint32_t rlen = 0, clen = 0, left = p->message.payload.len, got = 0;

        /* Copy properties first: they point into rx_buf, which the payload read reuses. */
        if (p->prop.rx.has_response_topic && p->prop.response_topic.size < sizeof rtopic) {
            rlen = p->prop.response_topic.size;
            memcpy(rtopic, p->prop.response_topic.utf8, rlen);
        }
        if (p->prop.rx.has_correlation_data && p->prop.correlation_data.len <= sizeof corr) {
            clen = p->prop.correlation_data.len;
            memcpy(corr, p->prop.correlation_data.data, clen);
        }
        while (left > 0) {                         /* drain it all, or the stream desynchronises */
            uint8_t *dst = got < sizeof body ? body + got : scratch;
            uint32_t room = got < sizeof body ? sizeof body - got : sizeof scratch;
            int n = mqtt_read_publish_payload(c, dst, MIN(left, room));
            if (n == -EAGAIN) {                    /* the rest is still on its way */
                struct zsock_pollfd more = { c->transport.tcp.sock, ZSOCK_POLLIN };
                if (zsock_poll(&more, 1, 2000) > 0) { continue; }
            }
            if (n <= 0) { break; }
            got += n; left -= n;
        }
        if (left > 0) { connected = false; break; }   /* incomplete: send no PUBACK */
        if (got > sizeof body) {
            printk("cmd dropped: %u bytes is too long\n", got);
        } else {
            printk("cmd: %.*s\n", (int)got, body);
        }
        if (p->message.topic.qos == MQTT_QOS_1_AT_LEAST_ONCE) {
            struct mqtt_puback_param ack = { .message_id = p->message_id };
            mqtt_publish_qos1_ack(c, &ack);
        }
        if (rlen > 0 && got <= sizeof body) {
            struct mqtt_binstr cd = { .data = corr, .len = clen };
            publish((const uint8_t *)rtopic, rlen, "{\"ok\":true}", 11, false,
                    clen ? &cd : NULL, false);
        }
        break; }
    case MQTT_EVT_PUBACK:
        if (evt->param.puback.reason_code >= 0x80) {
            printk("PUBLISH refused: 0x%02x\n", evt->param.puback.reason_code);
        }
        break;
    case MQTT_EVT_DISCONNECT:
        connected = false;                         /* the loop below tears down and backs off */
        break;
    default: break;
    }
}

static void client_setup(void)
{
    mqtt_client_init(&client);
    client.broker           = (struct sockaddr *)&broker;
    client.evt_cb           = on_mqtt;
    client.client_id.utf8   = (const uint8_t *)"d1";
    client.client_id.size   = 2;
    client.protocol_version = MQTT_VERSION_5_0;
    client.clean_session    = 0;                /* keep the session and its queued commands */
    client.keepalive        = 30;
    client.rx_buf = rx_buf; client.rx_buf_size = sizeof rx_buf;
    client.tx_buf = tx_buf; client.tx_buf_size = sizeof tx_buf;
    client.transport.type   = MQTT_TRANSPORT_NON_SECURE;   /* MQTT_TRANSPORT_SECURE for TLS */
#ifdef CONFIG_MQTT_LIB_TLS
    d1_tls_setup(&client);               /* tls.c: switches the transport to TLS */
#endif

    /* CONNECT properties: cap what the broker may send us. */
    client.prop.session_expiry_interval = 300;
    client.prop.receive_maximum         = 4;
    client.prop.maximum_packet_size     = sizeof rx_buf;

    /* Retained will, held back 10 s so a quick reconnect does not flap presence. */
    client.will_topic    = &will_topic;
    client.will_message  = &will_msg;
    client.will_retain   = 1;
    client.will_prop.will_delay_interval = 10;
}

static void mqtt_thread(void *a, void *b, void *c)
{
    uint32_t backoff_ms = 1000;
    (void)a; (void)b; (void)c;

    for (;;) {
        uint32_t began = k_uptime_get_32();
        client_setup();
        if (mqtt_connect(&client) == 0) {
            struct zsock_pollfd fds = { .fd = client.transport.tcp.sock, .events = ZSOCK_POLLIN };
            char text[48];
            bool ok = true, was_up = false;

            while (ok) {
                int wait = mqtt_keepalive_time_left(&client);
                if (wait < 0 || wait > 100) { wait = 100; }   /* also wake to drain the queue */
                if (zsock_poll(&fds, 1, wait) < 0) { break; }
                if (fds.revents & ZSOCK_POLLIN) { ok = mqtt_input(&client) == 0; }
                if (fds.revents & (ZSOCK_POLLERR | ZSOCK_POLLHUP | ZSOCK_POLLNVAL)) { ok = false; }
                if (ok) { int r = mqtt_live(&client); ok = (r == 0 || r == -EAGAIN); }
                if (ok && connected && k_msgq_get(&readings, text, K_NO_WAIT) == 0) {
                    ok = publish((const uint8_t *)"dev/d1/telemetry", 16, text, strlen(text),
                                 false, NULL, true) == 0;
                }
                if (connected) { was_up = true; }
                if (was_up && !connected) { ok = false; }   /* DISCONNECT arrived */
                if (client.unacked_ping > 1) { ok = false; }
            }
            mqtt_abort(&client);
            connected = false;
            if (k_uptime_get_32() - began >= 60000) { backoff_ms = 1000; }   /* only a session that lasted resets the delay */
            printk("session down\n");
        } else {
            printk("TCP connect failed\n");
        }
        printk("retry in %u ms (plus jitter)\n", backoff_ms);
        k_sleep(K_MSEC(backoff_ms + (k_uptime_get_32() % 500)));   /* jittered backoff */
        if (backoff_ms < 60000) { backoff_ms *= 2; }
    }
}

K_THREAD_STACK_DEFINE(mqtt_stack, 4096);
static struct k_thread mqtt_tcb;

int main(void)
{
    int k = 0;
    char text[48];

    broker.sin_family = AF_INET;
    broker.sin_port = htons(D1_BROKER_PORT);
    zsock_inet_pton(AF_INET, "127.0.0.1", &broker.sin_addr);
    k_thread_create(&mqtt_tcb, mqtt_stack, K_THREAD_STACK_SIZEOF(mqtt_stack), mqtt_thread, NULL, NULL, NULL,
                    K_PRIO_PREEMPT(8), 0, K_NO_WAIT);
    for (;;) {
        snprintf(text, sizeof text, "{\"t\":%d.%d}", 21 + k / 10, k % 10);
        k++;
        if (k_msgq_put(&readings, text, K_NO_WAIT) != 0) { printk("queue full\n"); }
        k_sleep(K_SECONDS(1));
    }
    return 0;
}
