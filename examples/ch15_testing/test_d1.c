/* test_d1.c: unit tests of the d1 client with no sockets. The platform hooks are fakes: a scripted byte stream stands in
 * for the broker, a log collects what the client sends, and the clock is a variable the test advances. */
#include <stdio.h>
#include <string.h>
#include "d1_client.h"

#define KA_MS 60000u                      /* KEEPALIVE_S in d1_client.c */

static uint8_t  rx[1024]; static int rx_len, rx_pos;   /* what the broker "sends" */
static uint8_t  tx[1024]; static int tx_len;                     /* what the client sent */
static uint32_t clock_ms;
static char     cmd[64]; static int cmd_n, cmd_calls;
static int      fail_send_after = -1, sends;

int net_send(const uint8_t *b, int n)
{
    if (fail_send_after >= 0 && sends++ >= fail_send_after) return -1;
    memcpy(tx + tx_len, b, (size_t)n); tx_len += n; return n;
}
int net_recv(uint8_t *b, int n)
{
    if (rx_pos + n > rx_len) return -1;                         /* the stream ended: a timeout on a real link */
    memcpy(b, rx + rx_pos, (size_t)n); rx_pos += n; return n;
}
int net_readable(void) { return rx_pos < rx_len; }
uint32_t now_ms(void) { return clock_ms; }
int read_sensor(char *o, int n) { return snprintf(o, (size_t)n, "{\"t\":21.5}"); }
void on_command(const char *p, int n) { memcpy(cmd, p, (size_t)n); cmd_n = n; cmd_calls++; }

static void reset(void)
{
    rx_len = rx_pos = tx_len = 0; clock_ms = 1000; cmd_n = cmd_calls = 0; fail_send_after = -1; sends = 0;
}
static void feed(const uint8_t *b, int n) { memcpy(rx + rx_len, b, (size_t)n); rx_len += n; }

static int failures, tests;
#define CHECK(name, cond) do { tests++; if (cond) printf("pass  %s\n", name); else { failures++; printf("FAIL  %s\n", name); } } while (0)

static const uint8_t CONNACK_OK[]  = { 0x20, 0x02, 0x00, 0x00 };
static const uint8_t CONNACK_BAD[] = { 0x20, 0x02, 0x00, 0x05 };       /* 5 = not authorized */
static const uint8_t SUBACK_OK[]   = { 0x90, 0x03, 0x00, 0x01, 0x01 };

static void dump(const char *label, const uint8_t *b, int n)
{
    printf("%s (%d bytes):", label, n);
    for (int i = 0; i < n; i++) printf(" %02X", b[i]);
    printf("\n");
}

int main(void)
{
    /* 1. The start-up sequence: what the client sends, byte for byte. */
    reset(); feed(CONNACK_OK, 4); feed(SUBACK_OK, 5);
    int rc = mqtt_start();
    CHECK("start succeeds against CONNACK 0 and SUBACK 1", rc == 0);
    CHECK("first packet is CONNECT (type 1)", tx_len > 0 && (tx[0] >> 4) == 1);
    CHECK("CONNECT flags are will, will QoS 1, will retain, persistent session (0x2C)", tx[9] == 0x2C);
    CHECK("keepalive field is 60", tx[10] == 0 && tx[11] == 60);
    dump("sent in start-up", tx, tx_len);

    /* 2. A refused connection. */
    reset(); feed(CONNACK_BAD, 4);
    CHECK("CONNACK 5 (not authorized) makes start fail", mqtt_start() != 0);

    /* 3. No reply at all. */
    reset();
    CHECK("no CONNACK makes start fail", mqtt_start() != 0);

    /* 4. A send that fails halfway through the start-up. */
    reset(); feed(CONNACK_OK, 4); feed(SUBACK_OK, 5); fail_send_after = 1;
    CHECK("second send failing makes start fail", mqtt_start() != 0);

    /* 5. A command at QoS 1 reaches the application and is acknowledged with its packet identifier. */
    reset(); feed(CONNACK_OK, 4); feed(SUBACK_OK, 5); mqtt_start(); tx_len = 0;
    const uint8_t pub[] = { 0x32, 0x14, 0x00, 0x0A, 'd','e','v','/','d','1','/','c','m','d', 0x12, 0x34, 'r','e','b','o','o','t' };
    feed(pub, sizeof pub);
    rc = mqtt_poll();
    CHECK("poll returns 0 after a command", rc == 0);
    CHECK("command text reaches on_command", cmd_calls == 1 && cmd_n == 6 && memcmp(cmd, "reboot", 6) == 0);
    CHECK("PUBACK carries packet identifier 0x1234", tx_len == 4 && tx[0] == 0x40 && tx[1] == 2 && tx[2] == 0x12 && tx[3] == 0x34);
    dump("sent after the command", tx, tx_len);

    /* 6. Silence: PINGREQ after half a keepalive, link declared dead after a whole one. */
    reset(); feed(CONNACK_OK, 4); feed(SUBACK_OK, 5); mqtt_start(); tx_len = 0;
    clock_ms += KA_MS / 2 - 1; mqtt_poll();
    CHECK("no PINGREQ one millisecond before half a keepalive", tx_len == 0 || tx[0] != 0xC0);
    tx_len = 0; clock_ms += 1; mqtt_poll();
    CHECK("PINGREQ at half a keepalive", tx_len >= 2 && tx[tx_len - 2] == 0xC0 && tx[tx_len - 1] == 0x00);
    clock_ms += KA_MS / 2 - 1;
    CHECK("link still alive one millisecond before a whole keepalive", mqtt_poll() == 0);
    clock_ms += 1;
    CHECK("link declared dead at a whole keepalive of silence", mqtt_poll() < 0);

    /* 7. A packet cut off in the middle (the stream ends before the body does). */
    reset(); feed(CONNACK_OK, 4); feed(SUBACK_OK, 5); mqtt_start(); tx_len = 0;
    feed(pub, 10);
    CHECK("truncated PUBLISH makes poll ask for a reconnect", mqtt_poll() < 0);

    /* 8. A packet larger than the 256 byte buffer is read through and dropped, and the packet behind it is read. */
    reset(); feed(CONNACK_OK, 4); feed(SUBACK_OK, 5); mqtt_start(); tx_len = 0;
    uint8_t big[400]; memset(big, 'x', sizeof big);
    big[0] = 0x30; big[1] = 0x80 | (390 & 0x7F); big[2] = 390 >> 7; big[3] = 0x00; big[4] = 0x0A; memcpy(big + 5, "dev/d1/cmd", 10);
    feed(big, 393);
    feed(pub, sizeof pub);
    int p8 = rx_pos;
    CHECK("a 393 byte PUBLISH is dropped, not copied past the buffer", mqtt_poll() == 0 && cmd_calls == 0 && rx_pos == p8 + 393);
    CHECK("the packet behind it is read", mqtt_poll() == 0 && cmd_calls == 1 && memcmp(cmd, "reboot", 6) == 0);

    /* 9. Telemetry is due: a QoS 0 PUBLISH with the sensor payload goes out. */
    reset(); feed(CONNACK_OK, 4); feed(SUBACK_OK, 5); mqtt_start(); tx_len = 0;
    clock_ms += 10000; mqtt_poll();
    CHECK("telemetry PUBLISH sent when due", tx_len > 0 && tx[0] == 0x30 && memcmp(tx + tx_len - 10, "{\"t\":21.5}", 10) == 0);

    /* 10. A SUBACK that ends after its first byte: the length field cannot be read. */
    reset(); feed(CONNACK_OK, 4); feed(SUBACK_OK, 1);
    CHECK("a SUBACK cut off after its first byte fails the start", mqtt_start() != 0);

    /* 11. A QoS 1 PUBLISH with an empty topic and no packet identifier: the payload length would be negative. */
    reset(); feed(CONNACK_OK, 4); feed(SUBACK_OK, 5); mqtt_start(); tx_len = 0;
    const uint8_t nopid[] = { 0x32, 0x02, 0x00, 0x00 };
    feed(nopid, sizeof nopid);
    CHECK("QoS 1 PUBLISH without a packet identifier is refused", mqtt_poll() < 0 && cmd_calls == 0);

    /* 12. A queued command that the broker sends between the CONNACK and the SUBACK. */
    reset(); feed(CONNACK_OK, 4); feed(pub, sizeof pub); feed(SUBACK_OK, 5);
    CHECK("a command between CONNACK and SUBACK does not fail the start", mqtt_start() == 0);
    CHECK("and it reaches the application", cmd_calls == 1 && memcmp(cmd, "reboot", 6) == 0);

    /* 13. A QoS 1 command too large for the buffer is dropped and still acknowledged. */
    reset(); feed(CONNACK_OK, 4); feed(SUBACK_OK, 5); mqtt_start(); tx_len = 0;
    big[0] = 0x32; big[15] = 0x56; big[16] = 0x78;              /* QoS 1, packet identifier 0x5678 */
    feed(big, 393);
    CHECK("a dropped QoS 1 command is acknowledged", mqtt_poll() == 0 && cmd_calls == 0 && tx_len == 4 && tx[0] == 0x40 && tx[2] == 0x56 && tx[3] == 0x78);

    /* 14. A broker that refuses the subscription. */
    reset(); feed(CONNACK_OK, 4);
    const uint8_t refused[] = { 0x90, 0x03, 0x00, 0x01, 0x80 };
    feed(refused, sizeof refused);
    CHECK("SUBACK 0x80 makes start fail", mqtt_start() != 0);

    printf("%d tests, %d failed\n", tests, failures);
    return failures != 0;
}
