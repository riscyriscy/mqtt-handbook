/* connmgr.c: the four states of Table 11.1. No sockets, no MQTT, no clock of its own. */
#include "connmgr.h"

void cm_init(cm_t *c, const cm_link_t *link, void *ctx)
{
    *c = (cm_t){ .link = link, .ctx = ctx, .state = CM_CONNECTING,
                 .delay_ms = CM_DELAY_MIN_MS };
}

void cm_step(cm_t *c, uint32_t now_ms, uint32_t random)
{
    switch (c->state) {
    case CM_CONNECTING:
        if (c->link->open(c->ctx) == 0) {
            c->since_ms = now_ms;
            c->state = CM_CONNECTED;
        } else {
            c->state = CM_DISCONNECTED;
        }
        break;
    case CM_CONNECTED:
        if (c->link->poll(c->ctx) < 0) {
            if (now_ms - c->since_ms > CM_STABLE_MS)  /* a short session proves nothing */
                c->delay_ms = CM_DELAY_MIN_MS;
            c->state = CM_DISCONNECTED;
        }
        break;
    case CM_DISCONNECTED:
        c->link->close(c->ctx);
        c->wait_ms = c->delay_ms + random % (c->delay_ms / 2);     /* base plus jitter */
        c->delay_ms = c->delay_ms < CM_DELAY_MAX_MS / 2 ? c->delay_ms * 2 : CM_DELAY_MAX_MS;
        c->since_ms = now_ms;
        c->state = CM_BACKING_OFF;
        break;
    case CM_BACKING_OFF:
        if (now_ms - c->since_ms >= c->wait_ms)    /* unsigned: correct across a wrap */
            c->state = CM_CONNECTING;
        break;
    }
}

const char *cm_name(cm_state_t s)
{
    static const char *const names[] = {
        "disconnected", "connecting", "connected", "backing off" };
    return names[s];
}
