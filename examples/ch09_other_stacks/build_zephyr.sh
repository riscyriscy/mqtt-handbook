#!/bin/sh
# Build the Zephyr d1 client for native_sim with host sockets. Usage: build_zephyr.sh ZEPHYR_DIR OUT_DIR [CERT_DIR]
# With CERT_DIR (ca.crt, d1.crt and d1.key, see tools/certs.sh) the client is built for TLS.
# ZEPHYR_DIR is a Zephyr checkout (the example was built with tag v4.5.1). No west workspace and no SDK are needed:
# the host's gcc is the toolchain. Python needs pyelftools, pyyaml, pykwalify, packaging and west.
# The TLS build also needs the mbedtls, tf-psa-crypto and tf-psa-crypto-drivers modules. They are taken from the
# directory that holds ZEPHYR_DIR, where tools/fetch_third_party.sh puts them, or from MODULES_DIR.
set -e
Z=${1:?zephyr dir}; OUT=${2:?out dir}
here=$(cd "$(dirname "$0")" && pwd)
conf=overlay-nsos.conf
mods=
if [ -n "$3" ]; then
  conf="$conf;overlay-tls.conf"
  m=${MODULES_DIR:-$(dirname "$Z")}
  if [ -d "$m/mbedtls" ]; then mods="$m/mbedtls;$m/tf-psa-crypto;$m/tf-psa-crypto-drivers"; fi
fi
export ZEPHYR_BASE=$Z ZEPHYR_TOOLCHAIN_VARIANT=host
cmake -GNinja -B "$OUT" -DBOARD=native_sim/native/64 -DEXTRA_CONF_FILE="$conf" ${3:+-DD1_CERT_DIR="$3"} ${mods:+"-DZEPHYR_MODULES=$mods"} \
  "$here/zephyr_d1" > "$OUT.cmake.log" 2>&1 \
  || { cat "$OUT.cmake.log"; exit 1; }
ninja -C "$OUT" > "$OUT.ninja.log" 2>&1 || { tail -30 "$OUT.ninja.log"; exit 1; }
grep -E "warning|error" "$OUT.ninja.log" || true
ls -l "$OUT/zephyr/zephyr.exe" | awk '{print $5, "zephyr.exe"}'
