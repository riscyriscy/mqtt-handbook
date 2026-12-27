/* connmgr.h: the connection manager of Table 11.1 as a state machine. It owns the states
 * and the delays. Sockets and MQTT are behind the three calls of cm_link_t, so the same
 * machine runs a real client and a test. */
#ifndef CONNMGR_H
#define CONNMGR_H

#include <stdint.h>

#define CM_DELAY_MIN_MS   1000u    /* the first delay */
#define CM_DELAY_MAX_MS  60000u    /* the cap */
#define CM_STABLE_MS     60000u    /* a session longer than this resets the delay */

typedef enum { CM_DISCONNECTED, CM_CONNECTING, CM_CONNECTED, CM_BACKING_OFF } cm_state_t;

typedef struct {
    int  (*open)(void *ctx);      /* TCP, CONNECT, CONNACK: 0 if accepted, else negative */
    int  (*poll)(void *ctx);      /* one turn of a live session: negative ends the link */
    void (*close)(void *ctx);     /* close the socket and forget the connection's state */
} cm_link_t;

typedef struct {
    const cm_link_t *link;
    void            *ctx;
    cm_state_t       state;
    uint32_t         delay_ms;    /* base of the next back-off */
    uint32_t         wait_ms;     /* the back-off being waited, with its jitter */
    uint32_t         since_ms;    /* when the session or the back-off began */
} cm_t;

void cm_init(cm_t *c, const cm_link_t *link, void *ctx);
/* Do the work of the present state, then move on if it has ended. */
void cm_step(cm_t *c, uint32_t now_ms, uint32_t random);
const char *cm_name(cm_state_t s);

#endif
