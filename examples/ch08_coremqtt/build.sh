#!/bin/bash
# Build the coreMQTT example on the FreeRTOS POSIX port. Usage: build.sh KERNEL_DIR COREMQTT_DIR OUT
# KERNEL_DIR is a FreeRTOS-Kernel checkout, COREMQTT_DIR the coreMQTT directory that holds source/.
set -eu
k=${1:?kernel dir}; c=${2:?coreMQTT dir}; out=${3:-out}
here=$(cd "$(dirname "$0")" && pwd)
port=$k/portable/ThirdParty/GCC/Posix
mkdir -p "$out"
inc=(-I"$here" -I"$k/include" -I"$port" -I"$port/utils" -I"$c/source/include" -I"$c/source/interface")
kernel=("$k/tasks.c" "$k/queue.c" "$k/list.c" "$k/timers.c" "$k/event_groups.c" "$k/stream_buffer.c"
        "$port/port.c" "$port/utils/wait_for_event.c" "$k/portable/MemMang/heap_3.c")
mqtt=("$c"/source/core_mqtt.c "$c"/source/core_mqtt_serializer.c "$c"/source/core_mqtt_serializer_private.c
      "$c"/source/core_mqtt_state.c "$c"/source/core_mqtt_prop_serializer.c "$c"/source/core_mqtt_prop_deserializer.c)
for f in "${kernel[@]}" "${mqtt[@]}"; do gcc -std=gnu11 -O1 -g -w "${inc[@]}" -c "$f" -o "$out/$(basename "$f" .c).o"; done
gcc -std=gnu11 -O1 -g -Wall -Wextra "${inc[@]}" "$here/mqtt_task.c" "$here/host_main.c" "$out"/*.o -lpthread -o "$out/mqtt_host"
echo "built $out/mqtt_host"
