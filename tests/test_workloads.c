#include "runt.h"
#include "ringbuf.h"
#include <string.h>
#include <unistd.h>

RUN_TEST_TYPE(buffer_ready, smoke)
{
    ringbuf q;
    unsigned char out;
    ringbuf_init(&q);
    RUNT_ASSERT_EQ(ringbuf_push(&q, 'Q'), 0);
    RUNT_ASSERT_EQ(ringbuf_pop(&q, &out), 0);
    RUNT_ASSERT_EQ(out, 'Q');
}

/* Exercise the queue and the target OS pipe together (including zero bytes). */
RUN_TEST_TYPE(pipe_to_ringbuf, integration)
{
    int fd[2];
    const unsigned char payload[] = {0x51, 0, 0x58, 0xff};
    unsigned char out[sizeof payload], byte;
    ringbuf q;
    ringbuf_init(&q);
    RUNT_ASSERT_EQ(pipe(fd), 0);
    RUNT_ASSERT_EQ(write(fd[1], payload, sizeof payload), sizeof payload);
    close(fd[1]);
    ssize_t n;
    while ((n = read(fd[0], &byte, 1)) == 1) RUNT_ASSERT_EQ(ringbuf_push(&q, byte), 0);
    close(fd[0]);
    RUNT_ASSERT_EQ(n, 0);
    RUNT_ASSERT_EQ(ringbuf_count(&q), sizeof payload);
    for (size_t i = 0; i < sizeof out; ++i) RUNT_ASSERT_EQ(ringbuf_pop(&q, &out[i]), 0);
    RUNT_ASSERT_MEMEQ(out, payload, sizeof out);
}

/* Compare the circular implementation with an independent shifting FIFO at
 * every step. Each iteration gets different but replayable input. */
RUN_TEST_TYPE(seeded_fifo_pressure, stress)
{
    uint32_t state = runt_seed(ctx);
    unsigned char fifo[RINGBUF_CAPACITY], byte = 0;
    size_t count = 0;
    ringbuf q;
    ringbuf_init(&q);
    for (unsigned step = 0; step < 50000; ++step) {
        state = state * UINT32_C(1664525) + UINT32_C(1013904223);
        if (state >> 31) {
            unsigned char input = (unsigned char)(state >> 16);
            int expected = count < sizeof fifo ? 0 : -1;
            RUNT_ASSERT_EQ(ringbuf_push(&q, input), expected);
            if (!expected) fifo[count++] = input;
        } else {
            RUNT_ASSERT_EQ(ringbuf_pop(&q, &byte), count ? 0 : -1);
            if (count) {
                RUNT_ASSERT_EQ(byte, fifo[0]);
                memmove(fifo, fifo + 1, --count);
            }
        }
        RUNT_ASSERT_EQ(ringbuf_count(&q), count);
    }
}
