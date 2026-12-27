/* connmgr_d1.c: the link that joins the connection manager to the d1 client of Chapter 6,
 * which is used unchanged. The file also provides the platform hooks of that client.
 * Usage: connmgr_d1 [port] */
#include <arpa/inet.h>
#include <netinet/in.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

#include "connmgr.h"
#include "d1_client.h"

#define ACK_MS       5000u
#define ANNOUNCE_ID  2            /* the packet identifier of the "online" PUBLISH */

static int      fd = -1, port = 1883;
static int      awaiting;         /* the PUBACK of the announcement has not arrived */
static uint32_t sent_ms;

/* ---- the platform hooks of the d1 client ---- */
int net_send(const uint8_t *buf, int len)
{ return (int)send(fd, buf, (size_t)len, MSG_NOSIGNAL); }

int net_recv(uint8_t *buf, int len)
{
    int got = 0;
    while (got < len) {
        struct pollfd p = { fd, POLLIN, 0 };
        if (poll(&p, 1, 2000) <= 0) return -1;
        int n = (int)recv(fd, buf + got, (size_t)(len - got), 0);
        if (n <= 0) return -1;
        got += n;
    }
    return len;
}

/* mqtt_poll calls this between packets, so a peek here sees the start of the next one. */
int net_readable(void)
{
    struct pollfd p = { fd, POLLIN, 0 };
    if (poll(&p, 1, 0) <= 0) return 0;
    uint8_t h[4];
    if (awaiting && recv(fd, h, 1, MSG_PEEK) == 1 && h[0] == 0x40 &&    /* PUBACK */
        recv(fd, h, sizeof h, MSG_PEEK | MSG_WAITALL) == 4 && h[3] == ANNOUNCE_ID)
        awaiting = 0;
    return 1;
}

uint32_t now_ms(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint32_t)((uint64_t)ts.tv_sec * 1000u + (uint64_t)ts.tv_nsec / 1000000u);
}

int read_sensor(char *out, int n) { return snprintf(out, (size_t)n, "{\"t\":21.5}"); }
void on_command(const char *p, int n) { printf("command %.*s\n", n, p); }

/* ---- the three calls of the connection manager ---- */
static int link_open(void *ctx)
{
    (void)ctx;
    struct sockaddr_in a = { .sin_family = AF_INET, .sin_port = htons((uint16_t)port) };
    inet_pton(AF_INET, "127.0.0.1", &a.sin_addr);
    fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0 || connect(fd, (struct sockaddr *)&a, sizeof a) != 0) return -1;
    if (mqtt_start() != 0) return -1;            /* CONNECT, SUBSCRIBE and "online" */
    awaiting = 1;
    sent_ms = now_ms();
    return 0;
}

static int link_poll(void *ctx)
{
    (void)ctx;
    if (awaiting && now_ms() - sent_ms >= ACK_MS) {
        printf("no PUBACK for the announcement\n");
        return -1;
    }
    return mqtt_poll();
}

static void link_close(void *ctx)
{
    (void)ctx;
    if (fd >= 0) close(fd);              /* no DISCONNECT: the broker publishes the will */
    fd = -1;
    awaiting = 0;
}

int main(int argc, char **argv)
{
    static const cm_link_t link = { link_open, link_poll, link_close };
    if (argc > 1) port = (int)strtol(argv[1], NULL, 10);
    setvbuf(stdout, NULL, _IOLBF, 0);
    srand(now_ms() ^ (unsigned)getpid());    /* two devices must not draw the same jitter */

    cm_t cm;
    cm_init(&cm, &link, NULL);
    for (;;) {
        cm_state_t was = cm.state;
        cm_step(&cm, now_ms(), (uint32_t)rand());
        if (cm.state != was) {
            printf("%s -> %s", cm_name(was), cm_name(cm.state));
            if (cm.state == CM_BACKING_OFF) printf(" (%.1f s)", cm.wait_ms / 1000.0);
            printf("\n");
        } else {
            usleep(20000);
        }
    }
}
