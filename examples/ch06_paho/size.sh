#!/bin/sh
# Build the d1 client for a Cortex-M4, then print the size, the stack use and any reference to malloc.
# Usage: size.sh PAHO_SRC_DIR
set -e
P=${1:?usage: size.sh PAHO_MQTTPACKET_SRC_DIR}
cd "$(dirname "$0")"
rm -rf m4 && mkdir m4
for f in d1_client.c $P/MQTTPacket.c $P/MQTTConnectClient.c $P/MQTTSerializePublish.c \
         $P/MQTTDeserializePublish.c $P/MQTTSubscribeClient.c $P/MQTTUnsubscribeClient.c; do
  arm-none-eabi-gcc -mcpu=cortex-m4 -mthumb -Os -ffunction-sections -fdata-sections -fstack-usage \
    -Wall -Wextra -Wno-unused-parameter -I"$P" -I. -c "$f" -o m4/$(basename "$f" .c).o
done
echo "--- arm-none-eabi-size -B -t m4/*.o"
arm-none-eabi-size -B -t m4/*.o
echo "--- stack use per function (bytes, from -fstack-usage)"
cat m4/*.su | awk -F'\t' '{split($1,a,":"); print $2 "\t" a[4] "\t" $3}' | sort -n -r | head -12
echo "--- undefined symbols in the linked set"
arm-none-eabi-ld -r -o m4/all.o m4/*.o 2>/dev/null || true
arm-none-eabi-nm -u m4/all.o
echo "--- references to malloc, calloc, realloc, free"
arm-none-eabi-nm -u m4/all.o | grep -E '^ +U (malloc|calloc|realloc|free)$' || echo "none"
