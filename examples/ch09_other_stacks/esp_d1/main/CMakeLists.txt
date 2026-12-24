# With -DD1_CERT_DIR=<dir with ca.crt, d1.crt and d1.key> the client is built for TLS.
if(D1_CERT_DIR)
    set(pem ${D1_CERT_DIR}/ca.crt ${D1_CERT_DIR}/d1.crt ${D1_CERT_DIR}/d1.key)
endif()
idf_component_register(SRCS "esp_d1.c" INCLUDE_DIRS "."
                       REQUIRES esp-mqtt nvs_flash esp_event esp_netif
                       EMBED_TXTFILES ${pem})
if(D1_CERT_DIR)
    target_compile_definitions(${COMPONENT_LIB} PRIVATE D1_TLS)
endif()
