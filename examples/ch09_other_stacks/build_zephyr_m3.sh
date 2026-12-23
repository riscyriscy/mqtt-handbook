#!/bin/sh
# Build the Zephyr d1 client for a Cortex-M3 (qemu_cortex_m3) to measure its size. Needs an arm-none-eabi toolchain and
# the cmsis and cmsis_6 modules of the Zephyr manifest. Usage: build_zephyr_m3.sh ZEPHYR_DIR CMSIS_DIR CMSIS6_DIR OUT_DIR
set -e
Z=${1:?zephyr dir}; C1=${2:?cmsis dir}; C6=${3:?cmsis_6 dir}; OUT=${4:?out dir}
here=$(cd "$(dirname "$0")" && pwd)
rm -rf "$OUT"
export ZEPHYR_BASE=$Z ZEPHYR_TOOLCHAIN_VARIANT=gnuarmemb GNUARMEMB_TOOLCHAIN_PATH=/usr
cmake -GNinja -B "$OUT" -DBOARD=qemu_cortex_m3 "-DZEPHYR_MODULES=$C1;$C6" -DEXTRA_CONF_FILE="$here/overlay-m3-size.conf" \
  "$here/zephyr_d1" > "$OUT.cmake.log" 2>&1 || { tail -30 "$OUT.cmake.log"; exit 1; }
ninja -C "$OUT" > "$OUT.ninja.log" 2>&1 || { tail -30 "$OUT.ninja.log"; exit 1; }
echo "--- memory regions"
grep -A3 "Memory region" "$OUT.ninja.log" | grep -E "FLASH|RAM"
echo "--- arm-none-eabi-size of the MQTT library objects and of the application"
arm-none-eabi-size -B -t $(find "$OUT/zephyr/subsys/net/lib/mqtt" "$OUT/CMakeFiles/app.dir" -name "*.obj") | sed "s#$OUT/##"
echo "--- malloc or free called by the MQTT library or the application"
arm-none-eabi-nm -u $(find "$OUT/zephyr/subsys/net/lib/mqtt" "$OUT/CMakeFiles/app.dir" -name "*.obj") | grep -E ' U (malloc|calloc|realloc|free|k_malloc|k_free)$' || echo none
