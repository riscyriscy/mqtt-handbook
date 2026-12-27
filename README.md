# The Embedded MQTT Handbook: companion code

This repository holds every program, script and captured output behind the examples in The Embedded MQTT Handbook by C. Paul Gordon (Embedded Think series). Each listing and each block of program output in the book comes from one of the files here, run against Eclipse Mosquitto 2.0.18 on Linux.

## Layout

| Directory | Contents |
|---|---|
| `tools/` | `mqttlab.py` (a small MQTT 3.1.1 and 5 packet library, a scratch broker, a logging proxy and a watcher, standard library only), `mqttpcap.py` (reads a tcpdump capture and prints the MQTT packets), `certs.sh` (a throwaway CA, a server certificate and client certificates), `fetch_third_party.sh` |
| `examples/ch01_first` to `examples/ch15_testing` | One directory per chapter that has a run |
| `captures/` | The output of each run as it was printed for the book |
| `run_all.sh` | Runs every example and writes its output to `out/` |

## What the examples need

Python 3.11 or later (3.13 was used), Mosquitto 2.0 with `mosquitto_pub` and `mosquitto_sub` on the path (the scratch broker starts `mosquitto` as `user root` and expects to be run as root, for example in a container), libmosquitto development files, tcpdump, gcc and make, clang 18 with the libFuzzer runtime for the fuzz targets, an `arm-none-eabi-gcc` for the size figures, cmake and ninja, valgrind, faketime, protoc (the Protocol Buffers compiler), tshark (Wireshark 4.2), openssl, the `paho-mqtt` package for Python (2.x) and pytest. The Zephyr example also needs `west`, `pyelftools`, `pyyaml`, `pykwalify`, `dtc` and `gperf`. The packet-level examples use only the Python standard library; the payload example in Chapter 10 also imports `cbor2`. The ESP-MQTT client runs of Chapter 9 also need ESP-IDF 5.5 (5.5.1 was used) with its environment exported and `libbsd-dev`, and `run_all.sh` skips those runs when `IDF_PATH` is not set. The two TLS runs of Chapter 9 make their own certificates with `tools/certs.sh`.

## Third-party sources

`tools/fetch_third_party.sh` clones the following into `third_party/` (ignored by git), each at the version the book used.

| Name | Version |
|---|---|
| Eclipse Paho Embedded C | commit 6035ea2d (2026-07-03, no release tag) |
| coreMQTT | v5.0.2 |
| FreeRTOS-Kernel | V11.3.3 |
| Zephyr | v4.5.1, with the cmsis, cmsis_6, mbedtls, tf-psa-crypto and tf-psa-crypto-drivers modules at the revisions of its manifest |
| ESP-MQTT | commit 837df41 (component version 1.2.0) |
| Eclipse Tahu (for `sparkplug_b.proto`) | commit 5736e40 (tag v1.0.7) |
| Eclipse Mosquitto RSMB | commit 36fd4ba (version 1.3.0.2) |

## Running

    tools/fetch_third_party.sh
    ./run_all.sh

Each example can also be run on its own, for example `python3 examples/ch03_delivery/delivery.py`. Times, port numbers and random client identifiers differ from run to run, so the output is compared with `captures/` by eye and not by `diff`.

## Licence

MIT, see `LICENSE`. The third-party sources keep their own licences and are not part of this repository.
