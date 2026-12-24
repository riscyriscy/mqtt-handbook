#!/bin/sh
# Build the ESP-MQTT d1 client for the ESP-IDF linux target. Usage: build_esp.sh ESP_MQTT_DIR BUILD_DIR [CERT_DIR]
# With CERT_DIR (ca.crt, d1.crt and d1.key, see tools/certs.sh) the client is built for TLS.
# Needs ESP-IDF 5.5 with its environment exported (IDF_PATH, idf.py) and libbsd-dev.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$2"
idf.py -C "$HERE/esp_d1" -B "$2" -DESP_MQTT="$1" ${3:+-DD1_CERT_DIR="$3"} -DSDKCONFIG="$2/sdkconfig" -DIDF_TARGET=linux --preview build > "$2/build.log" 2>&1
