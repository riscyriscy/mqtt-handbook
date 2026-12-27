/* d1_posix.c: the platform hooks on Linux sockets, and a main() that runs the d1 client. */
#include <arpa/inet.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>
#include "d1_client.h"

static int fd = -1;

int net_send(const uint8_t *buf, int len)
{ return (int)send(fd, buf, (size_t)len, MSG_NOSIGNAL); }

int net_recv(uint8_t *buf, int len)
{
    int got = 0;
    while (got < len) {
        struct pollfd p = { fd, POLLIN, 0 };
        if (poll(&p, 1, 2000) <= 0) return -1;                    /* bounded wait */
        int n = (int)recv(fd, buf + got, (size_t)(len - got), 0);
        if (n <= 0) return -1;
        got += n;
    }
    return len;
}

int net_readable(void)
{
    struct pollfd p = { fd, POLLIN, 0 };
    return poll(&p, 1, 0) > 0;
}

uint32_t now_ms(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint32_t)(ts.tv_sec * 1000u + ts.tv_nsec / 1000000u);
}

int read_sensor(char *out, int n)
{
    static int k;
    int len = snprintf(out, (size_t)n, "{\"t\":%d.%d}", 21 + k / 10, k % 10);
    k++;
    return len;
}

void on_command(const char *p, int n) { printf("cmd %.*s\n", n, p); fflush(stdout); }

static int dial(int port)
{
    int s = socket(AF_INET, SOCK_STREAM, 0);
    struct sockaddr_in a = { .sin_family = AF_INET, .sin_port = htons((uint16_t)port) };
    inet_pton(AF_INET, "127.0.0.1", &a.sin_addr);
    if (connect(s, (struct sockaddr *)&a, sizeof a) != 0) { close(s); return -1; }
    return s;
}

int main(int argc, char **argv)
{
    int port = argc > 1 ? atoi(argv[1]) : 1883;
    for (;;) {
        fd = dial(port);
        if (fd < 0 || mqtt_start() != 0) { printf("connect failed, retry in 1 s\n"); fflush(stdout); if (fd >= 0) close(fd); sleep(1); continue; }
        printf("connected\n"); fflush(stdout);
        unsigned seen = mqtt_dropped;
        while (mqtt_poll() >= 0) {
            if (mqtt_dropped != seen) {
                seen = mqtt_dropped;
                if (seen == 1 || seen % 25 == 0) { printf("dropped an oversize command, %u so far\n", seen); fflush(stdout); }
            }
            usleep(20000);
        }
        printf("link lost, reconnecting\n"); fflush(stdout);
        close(fd);
        sleep(1);
    }
}
