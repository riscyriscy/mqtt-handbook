#!/bin/sh
# Build coreMQTT and the example task for a Cortex-M4F, then print code size, RAM and stack use.
# Usage: size.sh KERNEL_DIR COREMQTT_DIR
set -e
k=${1:?kernel dir}; c=${2:?coreMQTT dir}
cd "$(dirname "$0")"
rm -rf m4 && mkdir m4
inc="-Iconfig_m4 -I. -I$k/include -I$k/portable/GCC/ARM_CM4F -I$c/source/include -I$c/source/interface"
for f in $c/source/core_mqtt.c $c/source/core_mqtt_serializer.c $c/source/core_mqtt_serializer_private.c \
         $c/source/core_mqtt_state.c $c/source/core_mqtt_prop_serializer.c $c/source/core_mqtt_prop_deserializer.c mqtt_task.c; do
  arm-none-eabi-gcc -mcpu=cortex-m4 -mthumb -mfloat-abi=hard -mfpu=fpv4-sp-d16 -Os -ffunction-sections -fdata-sections \
    -fstack-usage -fmacro-prefix-map=$c=coreMQTT -w $inc -c "$f" -o m4/$(basename "$f" .c).o
done
echo "--- arm-none-eabi-size -B -t m4/*.o"
arm-none-eabi-size -B -t m4/*.o
echo "--- the largest stack frames (bytes)"
cat m4/*.su | awk -F'\t' '{split($1,a,":"); print $2 "\t" a[4]}' | sort -n -r | head -8
echo "--- undefined symbols other than FreeRTOS, the transport and the C library string functions"
arm-none-eabi-ld -r -o m4/all.o m4/*.o 2>/dev/null
arm-none-eabi-nm -u m4/all.o | grep -v -E ' (x[A-Z]|v[A-Z]|ux|pv|transport_|mem|str|printf|puts|putchar)' || echo "none"
echo "--- references to malloc, calloc, realloc, free"
arm-none-eabi-nm -u m4/all.o | grep -E '^ +U (malloc|calloc|realloc|free)$' || echo "none"
