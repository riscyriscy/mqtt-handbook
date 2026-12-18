#!/bin/sh
# Build the two libFuzzer targets with clang and run each for SECONDS (default 60).
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
PAHO=${PAHO:-$HERE/../../third_party/paho.mqtt.embedded-c/MQTTPacket/src}
D1=$HERE/../ch06_paho
OUT=${OUT:-$(mktemp -d)}
SECS=${SECONDS_PER_TARGET:-60}
LIB="$PAHO/MQTTPacket.c $PAHO/MQTTConnectClient.c $PAHO/MQTTSerializePublish.c $PAHO/MQTTDeserializePublish.c $PAHO/MQTTSubscribeClient.c $PAHO/MQTTUnsubscribeClient.c"
FLAGS="-g -O1 -fsanitize=fuzzer,address,undefined -fno-sanitize-recover=undefined -Wno-unused-parameter -I$PAHO -I$D1"
clang $FLAGS -o "$OUT/fuzz_d1" "$HERE/fuzz_d1.c" "$D1/d1_client.c" $LIB
clang $FLAGS -o "$OUT/fuzz_exact" "$HERE/fuzz_exact.c" $LIB
for t in fuzz_d1 fuzz_exact; do
    mkdir -p "$OUT/corpus_$t"
    echo "== $t, $SECS s"
    (cd "$OUT" && "./$t" -max_total_time="$SECS" -max_len=300 -print_final_stats=1 "corpus_$t" 2>&1 | grep -E "^(#[0-9]+\s+(INITED|DONE)|stat::(number_of_executed_units|average_exec_per_sec|new_units_added|slowest_unit_time_sec|peak_rss_mb)|SUMMARY|ERROR|Done|artifact_prefix)" || true)
done
