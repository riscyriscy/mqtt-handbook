/* esp_msg.c: build MQTT 3.1.1 packets with the message builder of ESP-MQTT (lib/mqtt_msg/mqtt_msg.c), unchanged,
 * on a host. Prints each packet as hex, one per line: name, then bytes. */
#include <stdio.h>
#include <string.h>
#include "mqtt_msg.h"

static void dump(const char *name, mqtt_message_t *m)
{
    printf("%s:", name);
    for (size_t i = 0; i < m->length; i++) printf(" %02x", m->data[i]);
    printf("\n");
}

int main(void)
{
    mqtt_message_t *m = mqtt_msg_create(256);
    mqtt_connect_info_t info = { .client_id = "d1", .keepalive = 60, .clean_session = 1, .protocol_ver = MQTT_PROTOCOL_V_3_1_1 };
    dump("CONNECT d1 keepalive 60 clean", mqtt_msg_connect(m, &info));

    mqtt_connect_info_t will = { .client_id = "d1", .keepalive = 60, .clean_session = 0, .will_topic = "dev/d1/status",
                                 .will_message = "offline", .will_length = 7, .will_qos = 1, .will_retain = 1,
                                 .protocol_ver = MQTT_PROTOCOL_V_3_1_1 };
    dump("CONNECT with will, persistent", mqtt_msg_connect(m, &will));
    dump("PUBLISH QoS 0 t/a 21.5", mqtt_msg_publish(m, "t/a", "21.5", 4, 0, 0, 0));
    dump("PUBLISH QoS 1 retain t/a 21.5 id 7", mqtt_msg_publish(m, "t/a", "21.5", 4, 1, 1, 7));
    esp_mqtt_topic_t topics[] = { { "dev/d1/cmd", 1 } };
    dump("SUBSCRIBE dev/d1/cmd QoS 1 id 1", mqtt_msg_subscribe(m, topics, 1, 1));
    dump("PUBACK id 7", mqtt_msg_puback(m, 7));
    dump("PINGREQ", mqtt_msg_pingreq(m));
    dump("DISCONNECT", mqtt_msg_disconnect(m));
    mqtt_msg_destroy(m);
    return 0;
}
