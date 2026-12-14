#ifndef RUNT_H
#define RUNT_H

/*
 * runt.h - a tiny xUnit-style test framework for QNX.
 *
 * Tests are written as ordinary C functions. They register themselves at
 * link time via the RUN_TEST() macro, so a test runner executable only has
 * to call runt_run() once and the framework discovers every linked test.
 *
 * The runner prints TAP (Test Anything Protocol) to stdout, which any CI
 * system or a human reading the serial console can parse.
 *
 * Example:
 *
 *     #include <runt.h>
 *
 *     RUN_TEST(addition_works) {
 *         RUNT_ASSERT_EQ(2 + 2, 4);
 *     }
 *
 *     int main(void) {
 *         return runt_run();
 *     }
 *
 * Build it into a QNX image and boot it in QEMU; the serial log will show
 * "ok 1 - addition_works" and a final "1..N" plan.
 */

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Opaque per-test context handed to a test function. */
typedef struct runt_ctx runt_ctx;

/* Function signature for a test case. */
typedef void (*runt_test_fn)(runt_ctx *ctx);

/* A single registered test. */
typedef struct runt_test {
    const char    *name;   /* human readable test name */
    runt_test_fn   fn;     /* the test body */
    const char    *file;   /* source file, filled by RUN_TEST */
    unsigned       line;   /* source line, filled by RUN_TEST */
    struct runt_test *next;/* singly linked list, newest first */
} runt_test;

/*
 * Link-time registration.
 *
 * Each RUN_TEST expands to a function definition plus a constructor that
 * prepends a {name, fn, file, line} record onto a global list. Constructors
 * run before main(), so the list is populated by the time runt_run() is
 * called. No dynamic allocation at startup.
 */
#define RUN_TEST_CASE(name_)                                          \
    static void runt_case_##name_(runt_ctx *ctx);                     \
    static void runt_register_##name_(void) __attribute__((constructor)); \
    static void runt_register_##name_(void) {                         \
        extern runt_test *runt_tests_head;                            \
        static runt_test t = { #name_, runt_case_##name_,             \
                               __FILE__, __LINE__, 0 };               \
        t.next = runt_tests_head;                                     \
        runt_tests_head = &t;                                         \
    }                                                                 \
    static void runt_case_##name_(runt_ctx *ctx)

/* Public spelling used in test files. */
#define RUN_TEST(name_) RUN_TEST_CASE(name_)

/*
 * Assertions.
 *
 * A failed assertion records the failure against the current test and
 * unwinds the test body by longjmp so that the remaining assertions in the
 * same test do not run. The runner catches the jump and marks the test as
 * failed, then continues with the next test.
 */
void runt_fail(runt_ctx *ctx, const char *file, int line,
               const char *fmt, ...);

#define RUNT_ASSERT(cond)                                              \
    do {                                                               \
        if (!(cond)) {                                                 \
            runt_fail(ctx, __FILE__, __LINE__,                         \
                      "assertion failed: %s", #cond);                  \
        }                                                              \
    } while (0)

#define RUNT_ASSERT_EQ(actual, expected)                               \
    do {                                                               \
        long long _a = (long long)(actual);                            \
        long long _e = (long long)(expected);                          \
        if (_a != _e) {                                                \
            runt_fail(ctx, __FILE__, __LINE__,                         \
                      "%s == %s (got %lld, want %lld)",               \
                      #actual, #expected, _a, _e);                     \
        }                                                              \
    } while (0)

#define RUNT_ASSERT_NE(actual, unexpected)                             \
    do {                                                               \
        long long _a = (long long)(actual);                            \
        long long _n = (long long)(unexpected);                        \
        if (_a == _n) {                                                \
            runt_fail(ctx, __FILE__, __LINE__,                         \
                      "%s != %s (both %lld)", #actual, #unexpected, _a);\
        }                                                              \
    } while (0)

#define RUNT_ASSERT_STREQ(actual, expected)                            \
    runt_assert_streq(ctx, __FILE__, __LINE__, (actual), (expected),   \
                      #actual, #expected)

#define RUNT_ASSERT_TRUE(cond)                                         \
    do {                                                               \
        if (!(cond)) {                                                 \
            runt_fail(ctx, __FILE__, __LINE__,                         \
                      "expected true: %s", #cond);                     \
        }                                                              \
    } while (0)

void runt_assert_streq(runt_ctx *ctx, const char *file, int line,
                       const char *actual, const char *expected,
                       const char *actual_expr, const char *expected_expr);

/*
 * Skip the current test. Marks the test as skipped (a TAP "ok ... # SKIP")
 * and unwinds it, the same way a failure unwinds. Use it when a test cannot
 * run in the current environment, e.g.
 *
 *     RUNT_SKIP_IF(getenv("RUNT_STRESS") == NULL, "stress tests disabled");
 */
void runt_skip(runt_ctx *ctx, const char *reason);

#define RUNT_SKIP_IF(cond, reason)                                     \
    do {                                                               \
        if (cond) {                                                    \
            runt_skip(ctx, (reason));                                  \
        }                                                              \
    } while (0)

/*
 * Run every registered test and print TAP to stdout.
 *
 * Returns 0 if every test passed or was skipped, 1 otherwise, so main() can
 * return the result straight to the shell.
 */
int runt_run(void);

/* Diagnostics: number of tests discovered so far. */
int runt_test_count(void);

#ifdef __cplusplus
}
#endif

#endif /* RUNT_H */
