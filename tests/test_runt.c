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
