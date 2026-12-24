cmake_minimum_required(VERSION 3.20.0)
find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(d1_zephyr)
target_sources(app PRIVATE src/main.c)

# TLS build (overlay-tls.conf): turn the PEM files of D1_CERT_DIR into byte lists that tls.c includes.
if(CONFIG_MQTT_LIB_TLS)
  target_sources(app PRIVATE src/tls.c)
  set(gen ${ZEPHYR_BINARY_DIR}/include/generated)
  generate_inc_file_for_target(app ${D1_CERT_DIR}/ca.crt ${gen}/ca.inc)
  generate_inc_file_for_target(app ${D1_CERT_DIR}/d1.crt ${gen}/d1_crt.inc)
  generate_inc_file_for_target(app ${D1_CERT_DIR}/d1.key ${gen}/d1_key.inc)
endif()
