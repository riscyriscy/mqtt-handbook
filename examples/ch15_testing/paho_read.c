/* paho_read.c: what MQTTPacket_read returns when the stream ends right after the first byte of a SUBACK (0x90). */
#include <stdio.h>
#include <string.h>
#include "MQTTPacket.h"

static const unsigned char stream[] = { 0x90 };
static int pos;

static int get_bytes(unsigned char *b, int n)
{
    if (pos + n > (int)sizeof stream) { printf("  get_bytes(%d): stream ended, returns -1\n", n); return -1; }
    memcpy(b, stream + pos, (size_t)n); pos += n; printf("  get_bytes(%d): returns %d\n", n, n); return n;
}

int main(void)
{
    unsigned char buf[16];
    memset(buf, 0xEE, sizeof buf);
    printf("MQTTPacket_read on a stream that holds only the byte 0x90 (SUBACK):\n");
    int type = MQTTPacket_read(buf, sizeof buf, get_bytes);
    printf("returns %d (SUBACK is %d); buffer starts %02X %02X\n", type, SUBACK, buf[0], buf[1]);
    return 0;
}
