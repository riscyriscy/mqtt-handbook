#!/bin/sh
# Build and run the unit tests of the d1 client on the host. THIRD_PARTY defaults to ../../third_party.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
PAHO=${PAHO:-$HERE/../../third_party/paho.mqtt.embedded-c/MQTTPacket/src}
D1=$HERE/../ch06_paho
OUT=${OUT:-$(mktemp -d)}
gcc -Wall -Wextra -Wno-unused-parameter -fsanitize=address,undefined -g -I"$PAHO" -I"$D1" -o "$OUT/test_d1" \
    "$HERE/test_d1.c" "$D1/d1_client.c" "$PAHO/MQTTPacket.c" "$PAHO/MQTTConnectClient.c" "$PAHO/MQTTSerializePublish.c" \
    "$PAHO/MQTTDeserializePublish.c" "$PAHO/MQTTSubscribeClient.c" "$PAHO/MQTTUnsubscribeClient.c"
"$OUT/test_d1"
