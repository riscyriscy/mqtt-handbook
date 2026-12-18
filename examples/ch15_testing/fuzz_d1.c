/* fuzz_d1.c: libFuzzer target. The bytes the fuzzer makes up play the part of the broker's traffic after the connection is
 * up, and the real d1 client (d1_client.c with the Paho parser) reads them through the same hooks as in test_d1.c. */
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include "d1_client.h"

static const uint8_t *in; static size_t in_len, in_pos; static uint32_t clk;

int net_send(const uint8_t *b, int n) { (void)b; return n; }
int net_recv(uint8_t *b, int n)
{
    if (in_pos + (size_t)n > in_len) return -1;
    memcpy(b, in + in_pos, (size_t)n); in_pos += (size_t)n; return n;
}
int net_readable(void) { return in_pos < in_len; }
uint32_t now_ms(void) { return clk; }
int read_sensor(char *o, int n) { (void)n; o[0] = '1'; return 1; }
volatile uint8_t sink;
/* The contract of on_command: a payload length between 0 and the size of the client's buffer. Touch every payload byte. */
void on_command(const char *p, int n)
{
    if (n < 0 || n > 256) __builtin_trap();
    for (int i = 0; i < n; i++) sink ^= (uint8_t)p[i];
}

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)
{
    in = data; in_len = size; in_pos = 0; clk = 1000;
    for (int i = 0; i < 16 && mqtt_poll() >= 0; i++) { }
    return 0;
}
