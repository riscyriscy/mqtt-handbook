/* esp_d1.c: the d1 client on ESP-MQTT, MQTT 3.1.1. The library owns the task, the socket and the reconnects.
 * On a chip, start Wi-Fi or Ethernet before esp_mqtt_client_start(). The run of the book uses the linux target. */
#include <stdio.h>
#include <string.h>
#include "esp_event.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "mqtt_client.h"

#ifdef D1_TLS                   /* the three PEM files that main/CMakeLists.txt embeds */
extern const char ca_pem[] asm("_binary_ca_crt_start");
extern const char crt_pem[] asm("_binary_d1_crt_start");
extern const char key_pem[] asm("_binary_d1_key_start");
/* the name in the URI is checked against the certificate of the broker */
#define D1_BROKER_URI "mqtts://localhost:18883"
#endif
#ifndef D1_BROKER_URI
#define D1_BROKER_URI "mqtt://127.0.0.1:18883"
#endif

static volatile bool connected;
static char cmd[64];                     /* one command, assembled from the MQTT_EVENT_DATA fragments */

static void on_mqtt(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    esp_mqtt_event_handle_t e = data;
    (void)arg; (void)base;

    switch ((esp_mqtt_event_id_t)id) {
    case MQTT_EVENT_CONNECTED:
        connected = true;
        printf("connected, session present %d\n", e->session_present);
        /* Subscribe after every connect: the broker may have lost the session. */
        esp_mqtt_client_subscribe_single(e->client, "dev/d1/cmd", 1);
        esp_mqtt_client_enqueue(e->client, "dev/d1/status", "online", 0, 1, 1, true);
        break;
    case MQTT_EVENT_DISCONNECTED:
        connected = false;
        printf("disconnected\n");
        break;
    case MQTT_EVENT_SUBSCRIBED:          /* the payload is the list of return codes of the SUBACK */
        if (e->data_len < 1 || (uint8_t)e->data[0] >= 0x80) {
            printf("SUBSCRIBE refused\n");
            esp_mqtt_client_disconnect(e->client);
        }
        break;
    case MQTT_EVENT_DATA:                /* a message larger than the buffer arrives in several events */
        if (e->total_data_len >= (int)sizeof cmd) {
            if (e->current_data_offset == 0) printf("cmd dropped: %d bytes is too long\n", e->total_data_len);
            break;                       /* the library acknowledges it */
        }
        memcpy(cmd + e->current_data_offset, e->data, e->data_len);
        if (e->current_data_offset + e->data_len == e->total_data_len)
            printf("cmd: %.*s\n", e->total_data_len, cmd);
        break;
    case MQTT_EVENT_ERROR:
        printf("error type %d\n", e->error_handle->error_type);
        break;
    default:
        break;
    }
    fflush(stdout);
}

void app_main(void)
{
    ESP_ERROR_CHECK(esp_event_loop_create_default());

    const esp_mqtt_client_config_t cfg = {
        .broker.address.uri = D1_BROKER_URI,
#ifdef D1_TLS
        .broker.verification.certificate = ca_pem,       /* the CA that signed the broker */
        .credentials.authentication.certificate = crt_pem,      /* who this device is */
        .credentials.authentication.key = key_pem,
#endif
        .credentials.client_id = "d1",
        .session.disable_clean_session = true,      /* keep the session and its queued commands */
        .session.keepalive = 30,
        .session.last_will = { .topic = "dev/d1/status", .msg = "offline", .qos = 1, .retain = 1 },
        .network.reconnect_timeout_ms = 2000,       /* fixed; the default is 10000 */
        .outbox.limit = 4096,                       /* bytes of unacknowledged and waiting messages */
    };
    esp_mqtt_client_handle_t client = esp_mqtt_client_init(&cfg);
    ESP_ERROR_CHECK(esp_mqtt_client_register_event(client, MQTT_EVENT_ANY, on_mqtt, NULL));
    ESP_ERROR_CHECK(esp_mqtt_client_start(client));

    for (int k = 0;; k++) {
        char text[32];
        snprintf(text, sizeof text, "{\"t\":%d.%d}", 21 + k / 10, k % 10);
        /* enqueue never blocks on the network. store = true keeps the message while the link is down. */
        if (esp_mqtt_client_enqueue(client, "dev/d1/telemetry", text, 0, 1, 0, true) == -2)
            printf("outbox full, reading %d dropped\n", k);
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
}
