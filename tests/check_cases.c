/* Deliberately red fixtures for `make check`; not part of the example suite. */
#include "runt.h"
#include <math.h>

RUN_TEST(mismatched_bytes)
{
    const unsigned char a[] = {1, 0, 255}, b[] = {1, 0, 128};
    RUNT_ASSERT_MEMEQ(a, b, sizeof a);
}

RUN_TEST(mismatched_elements)
{
    const int a[] = {1000, -2}, b[] = {1000, -1};
    RUNT_ASSERT_ARRAY_EQ(a, b, 2);
}

RUN_TEST(nan_is_not_near) { RUNT_ASSERT_NEAR(NAN, 3, 1); }

RUN_TEST(xml_diagnostic) { RUNT_ASSERT_CONTAINS("<&\"\n\001", "missing"); }

/* Seed 1 fails both in the default negative fixture and in a multi-seed run. */
RUN_TEST_TYPE(replayable_input, stress) { RUNT_ASSERT_NE(runt_seed(ctx), 1); }

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static int mode(const char *s) { const char *m=getenv("RUNT_FIXTURE_MODE"); return m && !strcmp(m,s); }
static void setup_probe(runt_ctx *ctx) {
    fputs("fixture:setup\n", stderr);
    RUNT_ASSERT(!mode("setup-failure"));
}
static void cleanup_probe(runt_ctx *ctx) {
    fputs("fixture:teardown\n", stderr);
    RUNT_ASSERT(!mode("teardown-failure") && !mode("both-fail"));
}
RUN_TEST_FIXTURE(fixture_lifecycle, fixture, setup_probe, cleanup_probe) {
    fputs("fixture:body\n", stderr);
    RUNT_SKIP_IF(mode("skip"), "fixture skip");
    RUNT_ASSERT(!mode("body-failure") && !mode("both-fail"));
}
