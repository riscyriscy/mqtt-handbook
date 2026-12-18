#!/bin/bash
# certs.sh DIR: a test CA, a broker certificate for localhost and any number of device certificates.
# Usage: [KEYTYPE=rsa] [DAYS=3650] [SERVER_CN=localhost] certs.sh DIR [device-id ...]
# Keys are EC P-256 unless KEYTYPE=rsa (RSA 2048). For lab use only.
set -e
dir=$1; shift
DAYS=${DAYS:-3650}
SERVER_CN=${SERVER_CN:-localhost}
genkey() { if [ "$KEYTYPE" = rsa ]; then openssl genrsa -out "$1" 2048 2>/dev/null; else openssl ecparam -name prime256v1 -genkey -noout -out "$1" 2>/dev/null; fi; }
mkdir -p "$dir"; cd "$dir"
if [ ! -f ca.crt ]; then
  genkey ca.key
  openssl req -x509 -new -key ca.key -sha256 -days 3650 -subj "/CN=Lab CA" -out ca.crt \
      -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign" \
      -addext "subjectKeyIdentifier=hash" 2>/dev/null
  genkey server.key
  openssl req -new -key server.key -subj "/CN=$SERVER_CN" -out server.csr 2>/dev/null
  printf "subjectAltName=DNS:$SERVER_CN,IP:127.0.0.1\nkeyUsage=digitalSignature\nextendedKeyUsage=serverAuth\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\n" > server.ext
  openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial -sha256 -days $DAYS \
      -extfile server.ext -out server.crt 2>/dev/null
fi
for id in "$@"; do
  [ -f "$id.crt" ] && continue
  genkey "$id.key"
  openssl req -new -key "$id.key" -subj "/CN=$id" -out "$id.csr" 2>/dev/null
  printf "keyUsage=digitalSignature\nextendedKeyUsage=clientAuth\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\n" > "$id.ext"
  openssl x509 -req -in "$id.csr" -CA ca.crt -CAkey ca.key -CAcreateserial -sha256 -days 3650 \
      -extfile "$id.ext" -out "$id.crt" 2>/dev/null
done
