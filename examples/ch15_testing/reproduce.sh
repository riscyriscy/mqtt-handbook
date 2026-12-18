#!/bin/sh
# Reproduce the three faults that the fuzzers found, each from the input that the fuzzer saved.
#   1. d1_client.c with the test of the payload length removed (a copy made with sed), run on the input of fuzz_d1.
#   2. MQTTDeserialize_suback, run on an input of fuzz_exact built with -DSTRICT.
#   3. MQTTDeserialize_publish, run on an input of fuzz_exact built with -DSTRICT.
# Then the fixed client on the same input of fault 1.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
PAHO=${PAHO:-$HERE/../../third_party/paho.mqtt.embedded-c/MQTTPacket/src}
D1=$HERE/../ch06_paho
OUT=${OUT:-$(mktemp -d)}
LIB="$PAHO/MQTTPacket.c $PAHO/MQTTConnectClient.c $PAHO/MQTTSerializePublish.c $PAHO/MQTTDeserializePublish.c $PAHO/MQTTSubscribeClient.c $PAHO/MQTTUnsubscribeClient.c"
FLAGS="-g -O1 -fsanitize=fuzzer,address,undefined -fno-sanitize-recover=undefined -Wno-unused-parameter -I$PAHO -I$D1"
show() { grep -E "(ERROR: |^SUMMARY|^    #[0-9] )" | sed -E "s/^==[0-9]+==//; s/ on address 0x[0-9a-f]+ at pc.*//; s/^    (#[0-9]) 0x[0-9a-f]+ in /    \1 /; s# \(/.*##; s#/[^ ]*/##" | sed -E "s/^ +ERROR/ERROR/" | grep -v -E "fuzzer::|__sanitizer|__interceptor|_start|__libc|#[0-9] main$|#[0-9] 0x[0-9a-f]+ *$|SUMMARY: libFuzzer"; }

sed 's/ || plen < 0//' "$D1/d1_client.c" > "$OUT/d1_client_noguard.c"
clang $FLAGS -o "$OUT/fuzz_d1_noguard" "$HERE/fuzz_d1.c" "$OUT/d1_client_noguard.c" $LIB
clang $FLAGS -o "$OUT/fuzz_d1" "$HERE/fuzz_d1.c" "$D1/d1_client.c" $LIB
clang $FLAGS -DSTRICT -o "$OUT/fuzz_strict" "$HERE/fuzz_exact.c" $LIB
printf '\077\002\000\000\000\020\000\000\000\000' > "$OUT/in_client"
printf '\222\011\000\377\377\377\377\377\377\377\377\377\377\377\377\377\377' > "$OUT/in_suback"
printf '\073\002\000\000\000' > "$OUT/in_publish"

echo "== fault 1: a PUBLISH of QoS 1 with an empty topic and no packet identifier, in the client without the length test"
"$OUT/fuzz_d1_noguard" "$OUT/in_client" 2>&1 | show || true
echo
echo "== the same input in the client of Chapter 6"
if "$OUT/fuzz_d1" "$OUT/in_client" > /dev/null 2>&1; then echo "the input runs without an error"; else echo "the input fails"; fi
echo
echo "== fault 2: a SUBACK that holds 7 granted values when the caller has room for 4"
"$OUT/fuzz_strict" "$OUT/in_suback" 2>&1 | show || true
echo
echo "== fault 3: a PUBLISH whose remaining length is 2"
"$OUT/fuzz_strict" "$OUT/in_publish" 2>&1 | show || true
