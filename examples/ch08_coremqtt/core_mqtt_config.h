#ifndef CORE_MQTT_CONFIG_H
#define CORE_MQTT_CONFIG_H

/* coreMQTT 5.0.2 settings. The library logs nothing unless these macros are defined; the example prints errors. */
#ifdef MQTT_LOG
#include <stdio.h>
#define LogError(message) do { printf("coreMQTT: "); printf message; printf("\n"); } while (0)
#endif

#endif
