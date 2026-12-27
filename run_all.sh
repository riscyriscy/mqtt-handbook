#!/bin/bash
# Run every example in the book in order and write its output to out/NAME.txt. Needs tools/fetch_third_party.sh to have
# been run, and the tools listed in README.md. A line "ok" or "FAILED" is printed for each example; the output of
# a run is not compared with captures/ because times and random identifiers differ from run to run.
cd "$(dirname "$0")"
ROOT=$(pwd)
TP=${THIRD_PARTY:-$ROOT/third_party}
export PAHO=$TP/paho.mqtt.embedded-c/MQTTPacket/src
export FREERTOS_KERNEL=$TP/FreeRTOS-Kernel COREMQTT=$TP/coreMQTT
export ZEPHYR_BASE=$TP/zephyr ESP_MQTT=$TP/esp-mqtt
export RSMB=$TP/mosquitto.rsmb/rsmb/src/broker_mqtts SPARKPLUG_PROTO=$TP/tahu/sparkplug_b/sparkplug_b.proto
export PYTHONDONTWRITEBYTECODE=1
OUT=$ROOT/out; mkdir -p "$OUT"
SCRATCH=$(mktemp -d)
E=$ROOT/examples
failed=0

run() {   # run NAME COMMAND...
    name=$1; shift
    if "$@" > "$OUT/$name.txt" 2>&1; then echo "ok      $name"; else echo "FAILED  $name (see out/$name.txt)"; failed=$((failed + 1)); fi
}

run ch01_first          python3 $E/ch01_first/first.py
run ch01_http           python3 $E/ch01_first/http_size.py
run ch02_wire           python3 $E/ch02_wire/wire.py
run ch02_wire2          python3 $E/ch02_wire/wire2.py
run ch02_overhead       python3 $E/ch02_wire/overhead.py
run ch03_will_timing   python3 $E/ch03_delivery/will_timing.py
run ch03_delivery       python3 $E/ch03_delivery/delivery.py
run ch03_qos2_clients  python3 $E/ch03_delivery/qos2_clients.py
run ch04_mqtt5          python3 $E/ch04_mqtt5/mqtt5.py
run ch04_more          python3 $E/ch04_mqtt5/more.py
run ch05_broker         python3 $E/ch05_broker/broker.py
run ch05_websocket      python3 $E/ch05_broker/websocket.py
run ch06_build          make -C $E/ch06_paho d1_fast
run ch06_run            python3 $E/ch06_paho/run.py
run ch06_oversize       sh -c "make -C $E/ch06_paho d1_naive d1_fast >/dev/null && python3 $E/ch06_paho/oversize.py"
run ch06_size           sh $E/ch06_paho/size.sh $PAHO
run ch07_run            python3 $E/ch07_libmosquitto/run.py
run ch07_backoff        python3 $E/ch07_libmosquitto/backoff.py
run ch08_run            python3 $E/ch08_coremqtt/run.py
run ch08_size           sh $E/ch08_coremqtt/size.sh $FREERTOS_KERNEL $COREMQTT
run ch09_zephyr_run     python3 $E/ch09_other_stacks/run_zephyr.py
run ch09_zephyr_tls     python3 $E/ch09_other_stacks/run_zephyr_tls.py
run ch09_zephyr_size    sh $E/ch09_other_stacks/build_zephyr_m3.sh $ZEPHYR_BASE $TP/cmsis $TP/cmsis_6 $SCRATCH/zephyr_m3
run ch09_esp_defaults   sh $E/ch09_other_stacks/esp_defaults.sh $ESP_MQTT
run ch09_esp_msg        python3 $E/ch09_other_stacks/esp_msg/run.py
if [ -n "$IDF_PATH" ]; then       # ESP-IDF 5.5 with its environment exported, and libbsd-dev
run ch09_esp_run        env ESP_BUILD=$SCRATCH/esp python3 $E/ch09_other_stacks/run_esp.py
run ch09_esp_tls        env ESP_TLS_BUILD=$SCRATCH/esp_tls python3 $E/ch09_other_stacks/run_esp_tls.py
else echo "skipped ch09_esp_run and ch09_esp_tls (ESP-IDF is not set up)"; fi
run ch10_matching       python3 $E/ch10_payloads/matching.py
run ch10_sizes          python3 $E/ch10_payloads/sizes.py
run ch10_layout         sh -c "cc -Wall -o $SCRATCH/layout $E/ch10_payloads/layout.c && $SCRATCH/layout"
run ch11_storm          python3 $E/ch11_connections/storm.py
run ch11_clientid       python3 $E/ch11_connections/clientid.py
run ch11_keepalive      python3 $E/ch11_connections/keepalive.py
run ch11_timeless       python3 $E/ch11_connections/timeless.py
run ch11_connmgr        python3 $E/ch11_connections/run_connmgr.py
run ch12_commands       python3 $E/ch12_commands/commands.py
run ch12_request        python3 $E/ch12_commands/request.py
run ch12_nagle          python3 $E/ch12_commands/nagle.py
run ch13_security       python3 $E/ch13_security/security.py
run ch13_more          python3 $E/ch13_security/more.py
run ch14_mqttsn         python3 $E/ch14_fleet/mqttsn.py
run ch14_sparkplug      python3 $E/ch14_fleet/sparkplug.py
run ch14_sparkplug_device python3 $E/ch14_fleet/sparkplug_device.py
run ch14_retained       python3 $E/ch14_fleet/retained.py
run ch14_ota            python3 $E/ch14_fleet/ota.py
run ch14_datacost       python3 $E/ch14_fleet/datacost.py
run ch14_loadtest       python3 $E/ch14_fleet/loadtest.py
run ch14_shared         python3 $E/ch14_fleet/shared.py
run ch15_unit           sh $E/ch15_testing/run_unit.sh
run ch15_paho_read      sh -c "cc -I$PAHO -o $SCRATCH/paho_read $E/ch15_testing/paho_read.c $PAHO/MQTTPacket.c && $SCRATCH/paho_read"
run ch15_fuzz           sh $E/ch15_testing/run_fuzz.sh
run ch15_reproduce      sh $E/ch15_testing/reproduce.sh
run ch15_pytest         python3 -m pytest -p no:cacheprovider -v --no-header $E/ch15_testing
run ch15_pytest_naive   sh $E/ch15_testing/pytest_naive.sh
run ch15_capture        python3 $E/ch15_testing/capture.py
run ch15_clitools       python3 $E/ch15_testing/clitools.py
run ch15_tools         python3 $E/ch15_testing/tools.py

rm -rf "$SCRATCH"
echo "$failed example(s) failed"
exit $((failed != 0))
