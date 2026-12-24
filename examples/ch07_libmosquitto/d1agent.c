/* d1agent.c: MQTT 5 telemetry and command agent for embedded Linux (libmosquitto 2.x).
 * Build: cc -O2 -Wall -o d1agent d1agent.c -lmosquitto
 * Usage: d1agent [host [port [sample_seconds]]]
 * Environment: D1_TEMP_FILE (default /sys/class/thermal/thermal_zone0/temp), D1_WILL_DELAY (default 10 s),
 * D1_ID_FILE (default d1.lastid), D1_USER and D1_PASSWORD, D1_CAFILE, D1_CERT and D1_KEY (TLS). */
#include <mosquitto.h>
#include <mqtt_protocol.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#ifndef D1_NODELAY
#define D1_NODELAY 1
#endif
#ifndef D1_REPLY_QOS
#define D1_REPLY_QOS 1
#endif

#define T_STATUS "dev/d1/status"
#define T_TELEM  "dev/d1/telemetry"
#define T_CMD    "dev/d1/cmd"
#define T_CFG    "dev/d1/cfg"
#ifndef MAX_WAITING
#define MAX_WAITING 32                   /* publishes without a PUBACK; libmosquitto sets no limit of its own */
#endif

static atomic_int waiting;
static atomic_int interval;               /* seconds between samples: from the command line, then from dev/d1/cfg */
static volatile sig_atomic_t stop;
static void on_signal(int s) { (void)s; stop = 1; }

static double read_temp_c(void)
{
    const char *path = getenv("D1_TEMP_FILE");
    FILE *f = fopen(path ? path : "/sys/class/thermal/thermal_zone0/temp", "r");
    long milli = 0;
    if (f) { if (fscanf(f, "%ld", &milli) != 1) milli = 0; fclose(f); }
    return milli / 1000.0;                       /* 0.0 if the zone is absent */
}

/* Publish and count the message until on_publish reports it done. A QoS 1 publish made while the link is down returns
 * MOSQ_ERR_NO_CONN, but the library keeps the message and sends it after the reconnect. */
static int publish(struct mosquitto *m, const char *topic, const char *text, int qos, bool retain, const mosquitto_property *p)
{
    int rc = mosquitto_publish_v5(m, NULL, topic, (int)strlen(text), text, qos, retain, p);
    if (rc == MOSQ_ERR_SUCCESS || (rc == MOSQ_ERR_NO_CONN && qos > 0)) waiting++;
    return rc;
}

/* A command can arrive twice. "41:reboot" carries an identifier, and the agent runs it only if the identifier is ahead
 * of the last one. The subtraction is modulo 65536, so the test holds when the 16-bit counter wraps: ahead means 1 to
 * 32767 steps. The new value is on disk before the command runs. */
static bool first_time(unsigned long id)
{
    const char *path = getenv("D1_ID_FILE") ? getenv("D1_ID_FILE") : "d1.lastid";
    unsigned last = 0;
    FILE *f = fopen(path, "r");
    bool have = f && fscanf(f, "%u", &last) == 1;
    if (f) fclose(f);
    if (have && (uint16_t)(id - last - 1) >= 0x7fff) return false;

    char tmp[256];
    snprintf(tmp, sizeof tmp, "%s.tmp", path);
    if (!(f = fopen(tmp, "w"))) return false;            /* a command that cannot be recorded is not run */
    fprintf(f, "%u\n", (unsigned)(uint16_t)id);
    bool ok = fflush(f) == 0 && fsync(fileno(f)) == 0;
    return fclose(f) == 0 && ok && rename(tmp, path) == 0;
}

static void on_publish(struct mosquitto *m, void *u, int mid, int reason, const mosquitto_property *props)
{
    (void)m; (void)u; (void)mid; (void)reason; (void)props;
    waiting--;
}

static void on_connect(struct mosquitto *m, void *u, int rc, int flags, const mosquitto_property *props)
{
    (void)u; (void)flags; (void)props;
    if (rc != 0) { fprintf(stderr, "connect refused: %s\n", mosquitto_connack_string(rc)); return; }
    printf("connected\n"); fflush(stdout);
    /* Runs again after every automatic reconnect, so subscribe and announce here. */
    mosquitto_subscribe_v5(m, NULL, T_CMD, 1, MQTT_SUB_OPT_NO_LOCAL | MQTT_SUB_OPT_SEND_RETAIN_NEVER, NULL);
    mosquitto_subscribe_v5(m, NULL, T_CFG, 1, MQTT_SUB_OPT_SEND_RETAIN_ALWAYS, NULL);   /* the retained configuration */
    publish(m, T_STATUS, "online", 1, true, NULL);
}

static void on_disconnect(struct mosquitto *m, void *u, int rc, const mosquitto_property *props)
{
    (void)m; (void)u; (void)props;
    if (rc) { printf("connection lost: %s\n", mosquitto_strerror(rc)); fflush(stdout); }
}

static void on_subscribe(struct mosquitto *m, void *u, int mid, int n, const int *granted, const mosquitto_property *props)
{
    (void)m; (void)u; (void)mid; (void)props;
    for (int i = 0; i < n; i++)
        if (granted[i] >= 0x80) fprintf(stderr, "subscribe refused: 0x%02x\n", granted[i]);
}

static void on_message(struct mosquitto *m, void *u, const struct mosquitto_message *msg, const mosquitto_property *props)
{
    char *resp = NULL;
    void *corr = NULL;
    uint16_t clen = 0;
    (void)u;

    char text[64], *end;
    snprintf(text, sizeof text, "%.*s", msg->payloadlen, msg->payload ? (char *)msg->payload : "");
    if (strcmp(msg->topic, T_CFG) == 0) {
        int s;
        if (sscanf(text, "interval=%d", &s) == 1 && s >= 1 && s <= 3600) interval = s;
        printf("config: sample every %d s\n", (int)interval); fflush(stdout);
        return;
    }
    unsigned long id = strtoul(text, &end, 10);
    if (end != text && *end == ':' && !first_time(id))
        printf("command %lu seen before, not run\n", id);
    else
        printf("cmd on %s: %s\n", msg->topic, text);
    fflush(stdout);
    if (!mosquitto_property_read_string(props, MQTT_PROP_RESPONSE_TOPIC, &resp, false)) return;

    mosquitto_property *out = NULL;
    if (mosquitto_property_read_binary(props, MQTT_PROP_CORRELATION_DATA, &corr, &clen, false))
        mosquitto_property_add_binary(&out, MQTT_PROP_CORRELATION_DATA, corr, clen);
    publish(m, resp, "{\"ok\":true}", D1_REPLY_QOS, false, out);
    mosquitto_property_free_all(&out);            /* publish copies; the caller frees */
    free(resp); free(corr);
}

int main(int argc, char **argv)
{
    const char *host = argc > 1 ? argv[1] : "127.0.0.1";
    int port = argc > 2 ? atoi(argv[2]) : 1883;
    interval = argc > 3 ? atoi(argv[3]) : 10;
    const char *wd = getenv("D1_WILL_DELAY");
    mosquitto_property *cprops = NULL, *wprops = NULL;

    signal(SIGTERM, on_signal);
    signal(SIGINT, on_signal);
    mosquitto_lib_init();

    struct mosquitto *m = mosquitto_new("d1", false /* keep the session and its queued commands */, NULL);
    if (!m) return 1;
    mosquitto_int_option(m, MOSQ_OPT_PROTOCOL_VERSION, MQTT_PROTOCOL_V5);
    mosquitto_int_option(m, MOSQ_OPT_TCP_NODELAY, D1_NODELAY);   /* the default is off */
    const char *ca = getenv("D1_CAFILE");
    if (getenv("D1_USER"))
        mosquitto_username_pw_set(m, getenv("D1_USER"), getenv("D1_PASSWORD"));
    /* TLS: the CA that signed the server, then the certificate and key of this device. The host name is checked. */
    if (ca && mosquitto_tls_set(m, ca, NULL, getenv("D1_CERT"), getenv("D1_KEY"), NULL) != MOSQ_ERR_SUCCESS) {
        fprintf(stderr, "cannot load the TLS files\n");
        return 1;                                      /* never fall back to a plain connection */
    }
    mosquitto_connect_v5_callback_set(m, on_connect);
    mosquitto_disconnect_v5_callback_set(m, on_disconnect);
    mosquitto_subscribe_v5_callback_set(m, on_subscribe);
    mosquitto_message_v5_callback_set(m, on_message);
    mosquitto_publish_v5_callback_set(m, on_publish);
    mosquitto_reconnect_delay_set(m, 1, 60, true);     /* 1 s, growing to 60 s at most */

    mosquitto_property_add_int32(&cprops, MQTT_PROP_SESSION_EXPIRY_INTERVAL, 300);
    mosquitto_property_add_int16(&cprops, MQTT_PROP_RECEIVE_MAXIMUM, 8);
    mosquitto_property_add_int32(&wprops, MQTT_PROP_WILL_DELAY_INTERVAL, wd ? atoi(wd) : 10);
    if (mosquitto_will_set_v5(m, T_STATUS, 7, "offline", 1, true, wprops) != MOSQ_ERR_SUCCESS)
        mosquitto_property_free_all(&wprops);          /* the library owns it only on success */

    if (mosquitto_connect_bind_v5(m, host, port, 30, NULL, cprops) != MOSQ_ERR_SUCCESS)
        fprintf(stderr, "first connect failed; the loop will keep retrying\n");
    mosquitto_property_free_all(&cprops);
    mosquitto_loop_start(m);                           /* network thread: I/O, keep-alive, reconnect */

    for (unsigned sample = 1; !stop; sample++) {
        char json[64];
        mosquitto_property *p = NULL;
        snprintf(json, sizeof json, "{\"t\":%.1f,\"n\":%u}", read_temp_c(), sample);

        mosquitto_property_add_byte(&p, MQTT_PROP_PAYLOAD_FORMAT_INDICATOR, 1);
        mosquitto_property_add_string(&p, MQTT_PROP_CONTENT_TYPE, "application/json");
        mosquitto_property_add_int32(&p, MQTT_PROP_MESSAGE_EXPIRY_INTERVAL, 60);
        if (waiting >= MAX_WAITING) {
            printf("sample %u dropped: %d publishes waiting\n", sample, (int)waiting);
        } else {
            int rc = publish(m, T_TELEM, json, 1, false, p);
            if (rc == MOSQ_ERR_NO_CONN) printf("sample %u queued: no connection\n", sample);
            else if (rc != MOSQ_ERR_SUCCESS) printf("sample %u not sent: %s\n", sample, mosquitto_strerror(rc));
        }
        fflush(stdout);
        mosquitto_property_free_all(&p);
        for (int i = 0; i < interval * 10 && !stop; i++) usleep(100000);
    }

    /* A normal DISCONNECT suppresses the will, so say goodbye ourselves. */
    publish(m, T_STATUS, "offline", 1, true, NULL);
    usleep(200000);
    mosquitto_disconnect_v5(m, MQTT_RC_NORMAL_DISCONNECTION, NULL);
    mosquitto_loop_stop(m, false);
    mosquitto_destroy(m);
    mosquitto_lib_cleanup();
    return 0;
}
