/* d1agent.c: MQTT 5 telemetry and command agent for embedded Linux (libmosquitto 2.x).
 * Build: cc -O2 -Wall -o d1agent d1agent.c -lmosquitto
 * Usage: d1agent [host [port [sample_seconds]]]
 * Environment: D1_TEMP_FILE (default /sys/class/thermal/thermal_zone0/temp), D1_WILL_DELAY (default 10 s). */
#include <mosquitto.h>
#include <mqtt_protocol.h>
#include <signal.h>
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

static void on_connect(struct mosquitto *m, void *u, int rc, int flags, const mosquitto_property *props)
{
    (void)u; (void)flags; (void)props;
    if (rc != 0) { fprintf(stderr, "connect refused: %s\n", mosquitto_connack_string(rc)); return; }
    printf("connected\n"); fflush(stdout);
    /* Runs again after every automatic reconnect, so subscribe and announce here. */
    mosquitto_subscribe_v5(m, NULL, T_CMD, 1, MQTT_SUB_OPT_NO_LOCAL | MQTT_SUB_OPT_SEND_RETAIN_ALWAYS, NULL);
    mosquitto_publish_v5(m, NULL, T_STATUS, 6, "online", 1, true, NULL);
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

    printf("cmd on %s: %.*s\n", msg->topic, msg->payloadlen, (char *)msg->payload); fflush(stdout);
    if (!mosquitto_property_read_string(props, MQTT_PROP_RESPONSE_TOPIC, &resp, false)) return;

    mosquitto_property *out = NULL;
    if (mosquitto_property_read_binary(props, MQTT_PROP_CORRELATION_DATA, &corr, &clen, false))
        mosquitto_property_add_binary(&out, MQTT_PROP_CORRELATION_DATA, corr, clen);
    mosquitto_publish_v5(m, NULL, resp, 11, "{\"ok\":true}", D1_REPLY_QOS, false, out);
    mosquitto_property_free_all(&out);            /* publish copies; the caller frees */
    free(resp); free(corr);
}

int main(int argc, char **argv)
{
    const char *host = argc > 1 ? argv[1] : "127.0.0.1";
    int port = argc > 2 ? atoi(argv[2]) : 1883;
    int sample_s = argc > 3 ? atoi(argv[3]) : 10;
    const char *wd = getenv("D1_WILL_DELAY");
    mosquitto_property *cprops = NULL, *wprops = NULL;

    signal(SIGTERM, on_signal);
    signal(SIGINT, on_signal);
    mosquitto_lib_init();

    struct mosquitto *m = mosquitto_new("d1", true /* clean start */, NULL);
    if (!m) return 1;
    mosquitto_int_option(m, MOSQ_OPT_PROTOCOL_VERSION, MQTT_PROTOCOL_V5);
    mosquitto_int_option(m, MOSQ_OPT_TCP_NODELAY, D1_NODELAY);   /* the default is off */
    mosquitto_connect_v5_callback_set(m, on_connect);
    mosquitto_disconnect_v5_callback_set(m, on_disconnect);
    mosquitto_subscribe_v5_callback_set(m, on_subscribe);
    mosquitto_message_v5_callback_set(m, on_message);
    mosquitto_reconnect_delay_set(m, 1, 60, true);     /* 1 s doubling to 60 s */

    mosquitto_property_add_int32(&cprops, MQTT_PROP_SESSION_EXPIRY_INTERVAL, 300);
    mosquitto_property_add_int16(&cprops, MQTT_PROP_RECEIVE_MAXIMUM, 8);
    mosquitto_property_add_int32(&wprops, MQTT_PROP_WILL_DELAY_INTERVAL, wd ? atoi(wd) : 10);
    if (mosquitto_will_set_v5(m, T_STATUS, 7, "offline", 1, true, wprops) != MOSQ_ERR_SUCCESS)
        mosquitto_property_free_all(&wprops);          /* the library owns it only on success */

    if (mosquitto_connect_bind_v5(m, host, port, 30, NULL, cprops) != MOSQ_ERR_SUCCESS)
        fprintf(stderr, "first connect failed; the loop will keep retrying\n");
    mosquitto_property_free_all(&cprops);
    mosquitto_loop_start(m);                           /* network thread: I/O, keep-alive, reconnect */

    while (!stop) {
        char json[64];
        mosquitto_property *p = NULL;
        int n = snprintf(json, sizeof json, "{\"t\":%.1f}", read_temp_c());

        mosquitto_property_add_byte(&p, MQTT_PROP_PAYLOAD_FORMAT_INDICATOR, 1);
        mosquitto_property_add_string(&p, MQTT_PROP_CONTENT_TYPE, "application/json");
        mosquitto_property_add_int32(&p, MQTT_PROP_MESSAGE_EXPIRY_INTERVAL, 60);
        int rc = mosquitto_publish_v5(m, NULL, T_TELEM, n, json, 1, false, p);
        if (rc != MOSQ_ERR_SUCCESS) { printf("telemetry not sent: %s\n", mosquitto_strerror(rc)); fflush(stdout); }
        mosquitto_property_free_all(&p);
        for (int i = 0; i < sample_s * 10 && !stop; i++) usleep(100000);
    }

    /* A normal DISCONNECT suppresses the will, so say goodbye ourselves. */
    mosquitto_publish_v5(m, NULL, T_STATUS, 7, "offline", 1, true, NULL);
    usleep(200000);
    mosquitto_disconnect_v5(m, MQTT_RC_NORMAL_DISCONNECTION, NULL);
    mosquitto_loop_stop(m, false);
    mosquitto_destroy(m);
    mosquitto_lib_cleanup();
    return 0;
}
