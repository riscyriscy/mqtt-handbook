/* host_main.c: the platform of the coreMQTT example on a Linux host. FreeRTOS runs on its POSIX port (each task
 * is a thread), the transport is a non-blocking TCP socket, and a sensor task feeds the queue. */
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <unistd.h>
#include "FreeRTOS.h"
#include "task.h"
#include "queue.h"
#include "core_mqtt.h"

struct NetworkContext { int fd; };
typedef struct { char text[48]; } Reading_t;
extern QueueHandle_t readings;
void mqttTask(void *arg);

static int broker_port = 1883;

void host_assert_failed(const char *file, int line)
{
    fprintf(stderr, "assert %s:%d\n", file, line);
    abort();
}

void vApplicationMallocFailedHook(void) { fprintf(stderr, "malloc failed\n"); abort(); }

int32_t transport_send(NetworkContext_t *ctx, const void *buf, size_t n)
{
    ssize_t r = send(ctx->fd, buf, n, MSG_NOSIGNAL);
    if (r < 0) return (errno == EAGAIN || errno == EWOULDBLOCK) ? 0 : -1;
    return (int32_t)r;
}

/* recv must not block: 0 when nothing is waiting, negative on error or when the broker closed the connection. */
int32_t transport_recv(NetworkContext_t *ctx, void *buf, size_t n)
{
    ssize_t r = recv(ctx->fd, buf, n, 0);
    if (r == 0) return -1;
    if (r < 0) return (errno == EAGAIN || errno == EWOULDBLOCK) ? 0 : -1;
    return (int32_t)r;
}

/* The tick of the POSIX port is a signal, and it can interrupt connect() (EINTR). The attempt then counts as
 * failed, and the task tries again after its delay. */
int transport_connect(NetworkContext_t *ctx)
{
    ctx->fd = socket(AF_INET, SOCK_STREAM, 0);
    struct sockaddr_in a = { .sin_family = AF_INET, .sin_port = htons((uint16_t)broker_port) };
    inet_pton(AF_INET, "127.0.0.1", &a.sin_addr);
    if (connect(ctx->fd, (struct sockaddr *)&a, sizeof a) != 0) { close(ctx->fd); ctx->fd = -1; return -1; }
    fcntl(ctx->fd, F_SETFL, fcntl(ctx->fd, F_GETFL) | O_NONBLOCK);
    return 0;
}

void transport_disconnect(NetworkContext_t *ctx)
{
    if (ctx->fd >= 0) close(ctx->fd);
    ctx->fd = -1;
}

static void sensorTask(void *arg)
{
    (void)arg;
    for (int k = 0;; k++) {
        Reading_t r;
        snprintf(r.text, sizeof r.text, "{\"t\":%d.%d}", 21 + k / 10, k % 10);
        if (xQueueSend(readings, &r, 0) != pdTRUE) printf("sensor: queue full\n");
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
}

int main(int argc, char **argv)
{
    if (argc > 1) broker_port = atoi(argv[1]);
    setvbuf(stdout, NULL, _IOLBF, 0);
    readings = xQueueCreate(8, sizeof(Reading_t));
    xTaskCreate(mqttTask, "mqtt", 4096, NULL, 2, NULL);
    xTaskCreate(sensorTask, "sensor", 4096, NULL, 1, NULL);
    vTaskStartScheduler();
    return 0;
}
