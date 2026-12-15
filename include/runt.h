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
    const char *category;
    runt_test_fn setup, teardown;
} runt_test;

/*
 * Link-time registration.
 *
 * Each RUN_TEST expands to a function definition plus a constructor that
 * prepends a {name, fn, file, line} record onto a global list. Constructors
 * run before main(), so the list is populated by the time runt_run() is
 * called. No dynamic allocation at startup.
 */
#define RUN_TEST_FIXTURE(name_, category_, setup_, teardown_)         \
    static void runt_case_##name_(runt_ctx *ctx);                     \
    static void runt_register_##name_(void) __attribute__((constructor)); \
    static void runt_register_##name_(void) {                         \
        extern runt_test *runt_tests_head;                            \
        static runt_test t = { #name_, runt_case_##name_,             \
                               __FILE__, __LINE__, 0, #category_,     \
                               setup_, teardown_ };                   \
        t.next = runt_tests_head;                                     \
        runt_tests_head = &t;                                         \
    }                                                                 \
    static void runt_case_##name_(runt_ctx *ctx)

/* Public spelling used in test files. */
#define RUN_TEST_TYPE(name_, category_) RUN_TEST_FIXTURE(name_, category_, NULL, NULL)
#define RUN_TEST_CASE(name_) RUN_TEST_TYPE(name_, unit)
#define RUN_TEST(name_) RUN_TEST_CASE(name_)

/* A workload may use this seed for deterministic inputs; iterations start at 1. */
uint32_t runt_seed(const runt_ctx *ctx);
unsigned runt_iteration(const runt_ctx *ctx);

/*
 * Assertions.
 *
 * A failed assertion records the failure against the current test and
 * ends the isolated test process. The parent reports the failure and runs
 * the next test in a fresh process.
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

#define RUNT_ASSERT_FALSE(x) RUNT_ASSERT(!(x))
#define RUNT_ASSERT_NULL(p) RUNT_ASSERT((p) == NULL)
#define RUNT_ASSERT_NOT_NULL(p) RUNT_ASSERT((p) != NULL)
#define RUNT_ASSERT_LT(a, b) RUNT_ASSERT((a) < (b))
#define RUNT_ASSERT_LE(a, b) RUNT_ASSERT((a) <= (b))
#define RUNT_ASSERT_GT(a, b) RUNT_ASSERT((a) > (b))
#define RUNT_ASSERT_GE(a, b) RUNT_ASSERT((a) >= (b))

void runt_assert_near(runt_ctx *, const char *, int, double, double, double);
void runt_assert_memeq(runt_ctx *, const char *, int, const void *, const void *, size_t);
void runt_assert_contains(runt_ctx *, const char *, int, const char *, const char *);
#define RUNT_ASSERT_NEAR(a, b, tol) runt_assert_near(ctx, __FILE__, __LINE__, (a), (b), (tol))
#define RUNT_ASSERT_MEMEQ(a, b, n) runt_assert_memeq(ctx, __FILE__, __LINE__, (a), (b), (n))
#define RUNT_ASSERT_CONTAINS(s, part) runt_assert_contains(ctx, __FILE__, __LINE__, (s), (part))

/* Compare n scalar elements by value, not by their object representation. */
#define RUNT_ASSERT_ARRAY_EQ(a, b, n) do {                              \
    __typeof__(&(a)[0]) runt_left_ = (a);                              \
    __typeof__(&(b)[0]) runt_right_ = (b);                             \
    size_t runt_len_ = (n);                                            \
    for (size_t runt_i_ = 0; runt_i_ < runt_len_; ++runt_i_) {         \
        if (runt_left_[runt_i_] != runt_right_[runt_i_])               \
            runt_fail(ctx, __FILE__, __LINE__,                         \
                      "%s differs from %s at index %zu", #a, #b, runt_i_); \
    }                                                                  \
} while (0)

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
/* CLI entry point; status 2 means invalid selection, options, or runner error. */
int runt_run_args(int argc, char **argv);

/* Diagnostics: number of tests discovered so far. */
int runt_test_count(void);

#ifdef __cplusplus
}
#endif

#endif /* RUNT_H */
