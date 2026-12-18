/* fuzz_exact.c: libFuzzer target for the Paho parser alone. A packet is read with MQTTPacket_read exactly as the client does,
 * then copied into a heap block that ends where the packet ends, so that AddressSanitizer reports any read past the end of
 * the packet. The d1 client reads from a 256 byte buffer, where such a read stays inside the buffer and goes unnoticed.
 *
 * Two faults in the library that the first runs found are worked around here so that the fuzzer can look for others:
 * - MQTTDeserialize_publish reads the packet identifier of a QoS 1 or 2 packet without checking that the packet holds one,
 *   and then returns a negative payload length. The heap block has 2 spare bytes, and the target looks only at packets
 *   whose payload length is not negative. The d1 client rejects a negative length.
 * - MQTTDeserialize_suback tests `*count > maxcount` where `>=` is needed, so it can store maxcount + 1 values. The array
 *   passed in the SUBACK case has one spare element. */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "MQTTPacket.h"

/* Built with -DSTRICT the two workarounds are off, and the faults can be reproduced from the inputs in reproduce.sh. */
#ifdef STRICT
#define SPARE 0
#define SUBACK_ELEMS 4
#else
#define SPARE 2
#define SUBACK_ELEMS 5
#endif

static const uint8_t *in; static size_t in_len, in_pos;

static int get_bytes(unsigned char *b, int n)
{
    if (in_pos + (size_t)n > in_len) return -1;
    memcpy(b, in + in_pos, (size_t)n); in_pos += (size_t)n; return n;
}

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)
{
    uint8_t scratch[300];
    in = data; in_len = size; in_pos = 0;
    int type = MQTTPacket_read(scratch, sizeof scratch, get_bytes);
    if (type < 0) return 0;
    int rem, len = 1 + MQTTPacket_decodeBuf(scratch + 1, &rem) + rem;      /* header, length field, body */
    uint8_t *p = malloc((size_t)len + SPARE);          /* spare bytes: see the note above */
    memcpy(p, scratch, (size_t)len);
    switch (type) {
    case CONNACK: { unsigned char sp, rc; MQTTDeserialize_connack(&sp, &rc, p, len); break; }
    case PUBLISH: {
        unsigned char dup, ret; unsigned short id; int qos, plen; MQTTString t; unsigned char *pl;
        if (MQTTDeserialize_publish(&dup, &qos, &ret, &id, &t, &pl, &plen, p, len) == 1 && plen >= 0) {
            volatile uint8_t s = 0;
            for (int i = 0; i < plen; i++) s ^= pl[i];                       /* the payload must lie inside the packet */
            for (int i = 0; i < t.lenstring.len; i++) s ^= (uint8_t)t.lenstring.data[i];
        }
        break; }
    case SUBACK: { unsigned short id; int n, g[SUBACK_ELEMS]; MQTTDeserialize_suback(&id, 4, &n, g, p, len);   /* one spare element: see the note above */ break; }
    case PUBACK: { unsigned char t, d; unsigned short id; MQTTDeserialize_ack(&t, &d, &id, p, len); break; }
    default: break;
    }
    free(p);
    return 0;
}
