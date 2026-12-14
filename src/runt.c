/*
 * runt.c - implementation of the runt test runner.
 *
 * The runner is intentionally small and dependency-free so it links cleanly
 * into a QNX image. It uses setjmp/longjmp to turn a failed assertion into a
 * controlled unwind of a single test, which is the simplest way to stop a
 * test partway through without exceptions (QNX builds here are plain C).
 */

#include "runt.h"

#include <setjmp.h>
#include <stdio.h>
#include <stdarg.h>
#include <string.h>

/* Head of the global registration list. Test constructors prepend here. */
runt_test *runt_tests_head = NULL;

/* Per-test context that carries the jump target and pass/fail state. */
struct runt_ctx {
    jmp_buf  jump;         /* set in runt_run, jumped to by runt_fail/skip */
    int      failed;       /* set once a failure has been recorded */
    int      skipped;      /* set when the test called runt_skip */
    char     message[512]; /* first failure message, for the TAP diagnostic */
    const char *fail_file; /* source location of the first failure */
    int      fail_line;
    char     skip_reason[256]; /* reason text passed to runt_skip */
};

/* Count of registered tests. Kept cheap; the list is tiny. */
int runt_test_count(void)
{
    int n = 0;
    for (runt_test *t = runt_tests_head; t != NULL; t = t->next) {
        n++;
    }
    return n;
}

void runt_fail(runt_ctx *ctx, const char *file, int line, const char *fmt, ...)
{
    /*
     * Record only the first failure. Subsequent failures in the same test are
     * not interesting once we are about to unwind, so we ignore them.
     */
    if (!ctx->failed) {
        ctx->failed = 1;
        ctx->fail_file = file;
        ctx->fail_line = line;

        va_list ap;
        va_start(ap, fmt);
        vsnprintf(ctx->message, sizeof(ctx->message), fmt, ap);
        va_end(ap);
    }

    /* Unwind back into runt_run, which will mark the test failed. */
    longjmp(ctx->jump, 1);
}

void runt_skip(runt_ctx *ctx, const char *reason)
{
    ctx->skipped = 1;
    if (reason != NULL) {
        snprintf(ctx->skip_reason, sizeof(ctx->skip_reason), "%s", reason);
    } else {
        ctx->skip_reason[0] = '\0';
    }
    /* longjmp value 2 distinguishes a skip from a failure (1). */
    longjmp(ctx->jump, 2);
}

void runt_assert_streq(runt_ctx *ctx, const char *file, int line,
                       const char *actual, const char *expected,
                       const char *actual_expr, const char *expected_expr)
{
    if (actual == NULL || expected == NULL) {
        if (actual == expected) {
            return; /* both NULL counts as equal */
        }
        runt_fail(ctx, file, line, "%s vs %s (null pointer mismatch)",
                  actual_expr, expected_expr);
        return;
    }

    if (strcmp(actual, expected) != 0) {
        runt_fail(ctx, file, line, "%s == %s (got \"%s\", want \"%s\")",
                  actual_expr, expected_expr, actual, expected);
    }
}

/* Reverse the singly linked list so tests run in declaration order. */
static runt_test *reverse_list(runt_test *head)
{
    runt_test *prev = NULL;
    while (head != NULL) {
        runt_test *next = head->next;
        head->next = prev;
        prev = head;
        head = next;
    }
    return prev;
}

int runt_run(void)
{
    /*
     * Constructors prepend, so the list is in reverse source order. Reverse it
     * once for a stable, readable order that matches how a reader would expect
     * tests to appear.
     */
    runt_tests_head = reverse_list(runt_tests_head);

    /*
     * These counters are marked volatile because they live across a
     * setjmp/longjmp boundary: the compiler must not keep them in registers
     * that a longjmp could clobber.
     */
    volatile int total = runt_test_count();
    volatile int passed = 0;
    volatile int failed = 0;
    volatile int skipped = 0;
    volatile int index = 1;

    /* TAP header. Version 13 is the most widely understood dialect. */
    printf("TAP version 13\n");
    printf("1..%d\n", total);

    struct runt_ctx ctx;

    for (runt_test *t = runt_tests_head; t != NULL; t = t->next) {
        ctx.failed = 0;
        ctx.skipped = 0;
        ctx.message[0] = '\0';
        ctx.skip_reason[0] = '\0';
        ctx.fail_file = NULL;
        ctx.fail_line = 0;

        /*
         * setjmp returns 0 on the initial call (run the test), 1 when
         * runt_fail longjmps out, and 2 when runt_skip does.
         */
        int jump = setjmp(ctx.jump);
        if (jump == 0) {
            t->fn(&ctx);
        }

        if (jump == 2 || ctx.skipped) {
            skipped++;
            printf("ok %d - %s # SKIP %s\n", index, t->name,
                   ctx.skip_reason);
        } else if (ctx.failed) {
            failed++;
            printf("not ok %d - %s\n", index, t->name);
            printf("  ---\n");
            printf("  location: '%s:%d'\n", ctx.fail_file, ctx.fail_line);
            printf("  message: \"%s\"\n", ctx.message);
            printf("  ...\n");
        } else {
            passed++;
            printf("ok %d - %s\n", index, t->name);
        }
        index++;
    }

    if (failed == 0) {
        printf("# %d passed, %d skipped, 0 failed, %d total\n",
               passed, skipped, total);
    } else {
        printf("# %d passed, %d skipped, %d failed, %d total\n",
               passed, skipped, failed, total);
    }

    /* Make the serial console flush promptly. */
    fflush(stdout);

    return (failed == 0) ? 0 : 1;
}
