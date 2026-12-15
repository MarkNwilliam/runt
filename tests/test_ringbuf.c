/*
 * test_ringbuf.c - tests for the ring buffer code under test.
 *
 * These are ordinary runt tests. Most pass; one is deliberately written so it
 * fails, which proves the runner actually reports failures and not just a wall
 * of green. The failing test documents a known limitation of a fixed-capacity
 * push (it cannot hold more than RINGBUF_CAPACITY items) and is kept on
 * purpose so the demo shows both outcomes.
 */

#include <runt.h>
#include "ringbuf.h"

RUN_TEST(ringbuf_starts_empty)
{
    ringbuf rb;
    ringbuf_init(&rb);
    RUNT_ASSERT_EQ(ringbuf_count(&rb), 0);
}

RUN_TEST(ringbuf_push_then_pop)
{
    ringbuf rb;
    unsigned char out = 0;
    ringbuf_init(&rb);

    RUNT_ASSERT_EQ(ringbuf_push(&rb, 'A'), 0);
    RUNT_ASSERT_EQ(ringbuf_count(&rb), 1);

    RUNT_ASSERT_EQ(ringbuf_pop(&rb, &out), 0);
    RUNT_ASSERT_EQ(out, 'A');
    RUNT_ASSERT_EQ(ringbuf_count(&rb), 0);
}

RUN_TEST(ringbuf_fifo_order)
{
    ringbuf rb;
    unsigned char out = 0;
    ringbuf_init(&rb);

    for (unsigned char c = 'a'; c <= 'c'; c++) {
        RUNT_ASSERT_EQ(ringbuf_push(&rb, c), 0);
    }

    RUNT_ASSERT_EQ(ringbuf_pop(&rb, &out), 0);
    RUNT_ASSERT_EQ(out, 'a');
    RUNT_ASSERT_EQ(ringbuf_pop(&rb, &out), 0);
    RUNT_ASSERT_EQ(out, 'b');
    RUNT_ASSERT_EQ(ringbuf_pop(&rb, &out), 0);
    RUNT_ASSERT_EQ(out, 'c');
}

RUN_TEST(ringbuf_wraps_around)
{
    ringbuf rb;
    unsigned char out = 0;
    ringbuf_init(&rb);

    /* Fill and drain twice so head/tail wrap past the end of the array. */
    for (int round = 0; round < 2; round++) {
        for (unsigned char c = 0; c < RINGBUF_CAPACITY; c++) {
            RUNT_ASSERT_EQ(ringbuf_push(&rb, c), 0);
        }
        for (unsigned char c = 0; c < RINGBUF_CAPACITY; c++) {
            RUNT_ASSERT_EQ(ringbuf_pop(&rb, &out), 0);
            RUNT_ASSERT_EQ(out, c);
        }
    }
}

RUN_TEST(ringbuf_rejects_when_full)
{
    ringbuf rb;
    ringbuf_init(&rb);

    for (int i = 0; i < RINGBUF_CAPACITY; i++) {
        RUNT_ASSERT_EQ(ringbuf_push(&rb, (unsigned char)i), 0);
    }
    /* The next push must be refused because the buffer is full. */
    RUNT_ASSERT_EQ(ringbuf_push(&rb, 0xff), -1);
    RUNT_ASSERT_EQ(ringbuf_count(&rb), RINGBUF_CAPACITY);
}

RUN_TEST(ringbuf_pop_empty_fails)
{
    ringbuf rb;
    unsigned char out = 0;
    ringbuf_init(&rb);

    RUNT_ASSERT_EQ(ringbuf_pop(&rb, &out), -1);
}

RUN_TEST(ringbuf_clear_resets)
{
    ringbuf rb;
    ringbuf_init(&rb);

    for (int i = 0; i < 5; i++) {
        ringbuf_push(&rb, (unsigned char)i);
    }
    ringbuf_clear(&rb);
    RUNT_ASSERT_EQ(ringbuf_count(&rb), 0);
}

/*
 * Deliberate failure, opt-in: a fixed-capacity ring buffer cannot hold more
 * than RINGBUF_CAPACITY items, so this test asserts something false on
 * purpose to demonstrate the failure path and the TAP diagnostic output.
 *
 * By default it is skipped so a normal run is all green. Run the binary with
 * RUNT_DEMO_FAIL=1 in the environment to exercise the failure reporting.
 */

#include <stdlib.h>
#include <string.h>

RUN_TEST(ringbuf_known_limitation_fails_on_purpose)
{
    const char *demo = getenv("RUNT_DEMO_FAIL");
    RUNT_SKIP_IF(!demo || strcmp(demo, "1"),
                 "set RUNT_DEMO_FAIL=1 to demonstrate a failing test");

    ringbuf rb;
    ringbuf_init(&rb);

    for (int i = 0; i < RINGBUF_CAPACITY; i++) {
        ringbuf_push(&rb, (unsigned char)i);
    }
    /* This is wrong by design; it shows how a real failure is reported. */
    RUNT_ASSERT_EQ(ringbuf_count(&rb), RINGBUF_CAPACITY + 1);
}
