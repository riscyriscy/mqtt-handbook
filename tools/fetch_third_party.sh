#!/bin/sh
# Fetch the third-party sources that the examples build against, each at the version used in the book, into DEST
# (default: third_party next to this repository's top directory). Needs git and network access to github.com.
# Usage: tools/fetch_third_party.sh [DEST]
set -e
DEST=${1:-$(cd "$(dirname "$0")/.." && pwd)/third_party}
mkdir -p "$DEST"

# fetch NAME URL REF   (REF is a tag or a full commit hash)
fetch() {
    if [ -d "$DEST/$1/.git" ]; then echo "$1: present"; return; fi
    echo "$1: $3"
    mkdir -p "$DEST/$1"
    (cd "$DEST/$1" && git init -q && git remote add origin "$2" && git fetch -q --depth 1 origin "$3" && git checkout -q FETCH_HEAD)
}

fetch paho.mqtt.embedded-c https://github.com/eclipse/paho.mqtt.embedded-c   6035ea2d4922bb7558b444fb2a051743f3f1974b
fetch coreMQTT             https://github.com/FreeRTOS/coreMQTT              v5.0.2
fetch FreeRTOS-Kernel      https://github.com/FreeRTOS/FreeRTOS-Kernel       V11.3.3
fetch zephyr               https://github.com/zephyrproject-rtos/zephyr      v4.5.1
fetch cmsis                https://github.com/zephyrproject-rtos/cmsis       512cc7e895e8491696b61f7ba8066b4a182569b8
fetch cmsis_6              https://github.com/zephyrproject-rtos/cmsis_6     1c1840af7a7e757d6e2fec3ddb0e5ce0dfcc93c8
# Zephyr modules for the TLS build of Chapter 9, at the revisions of the Zephyr manifest.
fetch mbedtls              https://github.com/zephyrproject-rtos/mbedtls     c43f34b93797e81fd0257c30004dcd0ae332ae51
fetch tf-psa-crypto        https://github.com/zephyrproject-rtos/tf-psa-crypto  765af96a20a2b408474dcd950372ba9af4d26b62
fetch tf-psa-crypto-drivers https://github.com/zephyrproject-rtos/tf-psa-crypto-drivers edb74a92e602cd21a218836aff41a0600229978c
fetch esp-mqtt             https://github.com/espressif/esp-mqtt             837df413268a0e6056e7ff91fbcf7e55e7887bd0
fetch tahu                 https://github.com/eclipse-tahu/tahu              5736e404889d4b95910613040a99ba79589ffb13
fetch mosquitto.rsmb       https://github.com/eclipse/mosquitto.rsmb         36fd4ba9433da172f0af580eb6c1a3139b63c355

# The MQTT-SN example runs the RSMB broker, which has to be built once.
if [ ! -x "$DEST/mosquitto.rsmb/rsmb/src/broker_mqtts" ]; then
    echo "mosquitto.rsmb: make"
    (cd "$DEST/mosquitto.rsmb/rsmb/src" && make > /dev/null 2>&1) || echo "mosquitto.rsmb: build failed (only the MQTT-SN example needs it)"
fi
echo "done: $DEST"
