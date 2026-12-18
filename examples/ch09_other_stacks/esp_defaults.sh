#!/bin/sh
# Print the defaults of ESP-MQTT that matter on a small device, read from its own source.
# Usage: esp_defaults.sh ESP_MQTT_DIR
E=${1:?esp-mqtt dir}
echo "esp-mqtt version: $(sed -n 's/^version: //p' $E/idf_component.yml)"
echo "--- lib/include/mqtt_config.h"
grep -E "define (MQTT_RECON_DEFAULT_MS|MQTT_KEEPALIVE_TICK|MQTT_NETWORK_TIMEOUT_MS|MQTT_DEFAULT_RETRANSMIT_TIMEOUT_MS)" $E/lib/include/mqtt_config.h
echo "--- Kconfig defaults"
for k in MQTT_PROTOCOL_311 MQTT_PROTOCOL_5 MQTT_BUFFER_SIZE MQTT_TASK_STACK_SIZE MQTT_TASK_PRIORITY MQTT_POLL_READ_TIMEOUT_MS \
         MQTT_EVENT_QUEUE_SIZE MQTT_SKIP_PUBLISH_IF_DISCONNECTED MQTT_OUTBOX_EXPIRED_TIMEOUT_MS; do
  awk -v k="config $k" '$0 ~ k"$" {f=1} f && /default/ {print "'"$k"' = " $2; exit}' $E/Kconfig
done
echo "--- sizes of the sources (lines)"
wc -l $E/mqtt_client.c $E/mqtt5_client.c $E/lib/mqtt_msg/mqtt_msg.c $E/lib/mqtt_outbox.c | sed "s#$E/##"
