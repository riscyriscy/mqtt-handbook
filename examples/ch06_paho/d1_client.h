/* d1_client.h: the platform hooks and the two calls of the d1 client (MQTT 3.1.1 on Paho MQTTPacket). */
#ifndef D1_CLIENT_H
#define D1_CLIENT_H

#include <stdint.h>

/* The platform provides these. */
int      net_send(const uint8_t *buf, int len);  /* returns len, or a negative number on error */
int      net_recv(uint8_t *buf, int len);        /* waits for len bytes, bounded by a timeout; len or negative */
int      net_readable(void);                     /* 1 if a byte is waiting, else 0 */
uint32_t now_ms(void);
int      read_sensor(char *out, int n);          /* writes the payload, returns its length */
void     on_command(const char *p, int n);       /* a command arrived on dev/d1/cmd */

extern unsigned mqtt_dropped;  /* commands dropped because they did not fit: report this */

int mqtt_start(void);  /* CONNECT, SUBSCRIBE, announce online. 0 on success, negative otherwise */
int mqtt_poll(void);   /* call from the main loop. A negative return means: close the socket and reconnect */

#endif
