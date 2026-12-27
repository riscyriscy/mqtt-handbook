/* test_connmgr.c: every transition of Table 11.1, with a fake link and a clock that the test sets. */
#include <stdio.h>
#include "connmgr.h"

typedef struct { int open_result, poll_result, opens, closes; } fake_t;

static int  fake_open(void *p)  { fake_t *f = p; f->opens++; return f->open_result; }
static int  fake_poll(void *p)  { return ((fake_t *)p)->poll_result; }
static void fake_close(void *p) { ((fake_t *)p)->closes++; }
static const cm_link_t fake = { fake_open, fake_poll, fake_close };

static int failures, tests;
#define CHECK(name, cond) do { tests++; if (cond) printf("pass  %s\n", name); else { failures++; printf("FAIL  %s\n", name); } } while (0)

/* Disconnected, back off, and wait until the next attempt is due. Returns the delay that was used. */
static uint32_t back_off(cm_t *c, uint32_t *now)
{
    cm_step(c, *now, 0);                                   /* disconnected -> backing off, jitter 0 */
    uint32_t wait = c->wait_ms;
    *now += wait;
    cm_step(c, *now, 0);                                   /* backing off -> connecting */
    return wait;
}

int main(void)
{
    fake_t f = { 0 };
    cm_t c;
    uint32_t now = 1000;

    cm_init(&c, &fake, &f);
    CHECK("starts in connecting", c.state == CM_CONNECTING);
    cm_step(&c, now, 0);
    CHECK("an accepted CONNECT leads to connected", c.state == CM_CONNECTED && f.opens == 1);
    cm_step(&c, now + 10, 0);
    CHECK("a healthy session stays connected", c.state == CM_CONNECTED);

    f.poll_result = -1;
    cm_step(&c, now + 20, 0);
    CHECK("a link error leads to disconnected", c.state == CM_DISCONNECTED);
    cm_step(&c, now += 20, 0);
    CHECK("disconnected closes the link and backs off", c.state == CM_BACKING_OFF && f.closes == 1);
    cm_step(&c, now + c.wait_ms - 1, 0);
    CHECK("no attempt one millisecond early", c.state == CM_BACKING_OFF);
    cm_step(&c, now += c.wait_ms, 0);
    CHECK("the timer leads to connecting", c.state == CM_CONNECTING);

    f.open_result = -1;
    static const uint32_t expect[] = { 2000, 4000, 8000, 16000, 32000, 60000, 60000 };
    int doubled = 1;
    for (int i = 0; i < 7; i++) {
        cm_step(&c, now, 0);                               /* connecting -> disconnected */
        doubled &= back_off(&c, &now) == expect[i];
    }
    CHECK("failed attempts double the delay up to the cap", doubled);

    f.open_result = 0;
    f.poll_result = 0;
    cm_step(&c, now, 0);
    f.poll_result = -1;
    cm_step(&c, now += CM_STABLE_MS, 0);
    CHECK("a session of 60 s does not reset the delay", back_off(&c, &now) == 60000);

    f.poll_result = 0;
    cm_step(&c, now, 0);
    f.poll_result = -1;
    cm_step(&c, now += CM_STABLE_MS + 1, 0);
    CHECK("a longer session resets the delay", back_off(&c, &now) == CM_DELAY_MIN_MS);

    f.open_result = -1;
    cm_step(&c, now, 0);
    cm_step(&c, now, 999);
    CHECK("jitter is added to the base", c.wait_ms == 2999);

    c.state = CM_BACKING_OFF;
    c.since_ms = 0xFFFFFF00u;
    c.wait_ms = 1000;
    cm_step(&c, 100, 0);
    CHECK("no early attempt when the counter wraps", c.state == CM_BACKING_OFF);
    cm_step(&c, 744, 0);
    CHECK("the attempt is due after the wrap", c.state == CM_CONNECTING);

    printf("%d tests, %d failed\n", tests, failures);
    return failures != 0;
}
