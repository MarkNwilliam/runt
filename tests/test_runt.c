/*
 * test_runt.c - self-tests for the runt framework's assertions.
 *
 * These verify that the assertion macros behave correctly. They must all pass;
 * the deliberate failure that proves the failure path is in test_ringbuf.c.
 */

#include <runt.h>

RUN_TEST(assert_eq_passes_on_equal)
{
    RUNT_ASSERT_EQ(1 + 1, 2);
}

RUN_TEST(assert_ne_passes_on_different)
{
    RUNT_ASSERT_NE(3, 4);
}

RUN_TEST(assert_true_passes)
{
    RUNT_ASSERT_TRUE(1);
    RUNT_ASSERT(2 > 1);
}

RUN_TEST(assert_streq_passes)
{
    RUNT_ASSERT_STREQ("qnx", "qnx");
}

RUN_TEST(assert_bounds_and_pointers)
{
    int sample = 2, *p = &sample;
    RUNT_ASSERT_FALSE(sample == 0);
    RUNT_ASSERT_NOT_NULL(p);
    RUNT_ASSERT_NULL(NULL);
    RUNT_ASSERT_LT(sample++, 3);
    RUNT_ASSERT_LE(sample, 3);
    RUNT_ASSERT_GE(sample, 3);
    RUNT_ASSERT_GT(sample, 2);
}

RUN_TEST(assert_buffers_and_tolerance)
{
    const unsigned char a[] = {0, 128, 255}, b[] = {0, 128, 255};
    const int values[] = {0, 128, 255};
    RUNT_ASSERT_MEMEQ(a, b, sizeof a);
    RUNT_ASSERT_MEMEQ(NULL, NULL, 0);
    RUNT_ASSERT_ARRAY_EQ(a, values, 3);
    RUNT_ASSERT_CONTAINS("QNX 8.0", "8.0");
    RUNT_ASSERT_NEAR(0.1 + 0.2, 0.3, 1e-12);
}
