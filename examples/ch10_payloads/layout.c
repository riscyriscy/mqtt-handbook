/* layout.c: what the C compiler does to a struct that is sent as the payload. */
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

struct reading        { uint8_t humidity; uint32_t ts; uint16_t battery_mv; int16_t temp_centi; };
struct reading_sorted { uint32_t ts; uint16_t battery_mv; int16_t temp_centi; uint8_t humidity; };
struct __attribute__((packed)) reading_packed { uint8_t humidity; uint32_t ts; uint16_t battery_mv; int16_t temp_centi; };

#define SHOW(T, F) printf("  %-22s offset %2zu\n", #F, offsetof(struct T, F))

static void hex(const void *p, size_t n)
{
    for (size_t i = 0; i < n; i++) printf(" %02x", ((const uint8_t *)p)[i]);
    printf("\n");
}

static size_t put_be(uint8_t *o, uint32_t ts, int16_t t, uint8_t h, uint16_t b)
{
    o[0] = ts >> 24; o[1] = ts >> 16; o[2] = ts >> 8; o[3] = ts;
    o[4] = (uint16_t)t >> 8; o[5] = (uint16_t)t; o[6] = h; o[7] = b >> 8; o[8] = b;
    return 9;
}

int main(void)
{
    printf("struct reading { u8 humidity; u32 ts; u16 battery_mv; i16 temp_centi; }: sizeof %zu\n", sizeof(struct reading));
    SHOW(reading, humidity); SHOW(reading, ts); SHOW(reading, battery_mv); SHOW(reading, temp_centi);
    printf("the same fields ordered largest first: sizeof %zu\n", sizeof(struct reading_sorted));
    printf("the same struct, packed: sizeof %zu\n", sizeof(struct reading_packed));

    struct reading r;
    memset(&r, 0xAA, sizeof r);                       /* what an uninitialised struct leaks */
    r.humidity = 40; r.ts = 1767225600u; r.battery_mv = 3710; r.temp_centi = 2150;
    printf("\nbytes of struct reading, written field by field over a 0xAA background:\n ");
    hex(&r, sizeof r);
    memset(&r, 0, sizeof r);
    r.humidity = 40; r.ts = 1767225600u; r.battery_mv = 3710; r.temp_centi = 2150;
    printf("bytes of struct reading, after memset to 0:\n ");
    hex(&r, sizeof r);
    uint8_t o[16];
    size_t n = put_be(o, 1767225600u, 2150, 40, 3710);
    printf("the record built field by field in big endian, %zu bytes:\n ", n);
    hex(o, n);
    printf("this host stores a uint32 as:");
    uint32_t v = 1767225600u;
    hex(&v, 4);
    return 0;
}
