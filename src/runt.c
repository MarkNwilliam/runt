#include "runner_internal.h"
#include <fnmatch.h>
#include <errno.h>
#include <stdlib.h>
#include <string.h>

runt_test *runt_tests_head = NULL;

int runt_test_count(void)
{
    int n = 0;
    for (runt_test *t = runt_tests_head; t; t = t->next) ++n;
    return n;
}

static const char usage[] = "[--list|--list-types|--list-cases] [--type=TYPE] [--match=GLOB] [--source=FILE] [--repeat=1..10000] [--seed=UINT32] [--timeout-ms=1..3600000] [--junit=PATH]";

static int number(const char *s, unsigned long lo, unsigned long hi, unsigned *value)
{
    if (!*s || s[strspn(s, "0123456789")]) return 0;
    errno = 0;
    unsigned long n = strtoul(s, NULL, 10);
    if (errno || n < lo || n > hi) return 0;
    *value = (unsigned)n;
    return 1;
}

static int selected(const runt_test *t, const char *category, const char *pattern, const char *source)
{
    return (!category || !strcmp(t->category, category)) && !fnmatch(pattern, t->name, 0)
        && (!source || !strcmp(t->file, source));
}

int runt_run_args(int argc, char **argv)
{
    const char *pattern = "*", *report = NULL;
    const char *category = NULL, *source = NULL;
    unsigned timeout_ms = 5000, repeats = 1, seed = 1;
    int list = 0;
    for (int i = 1; i < argc; ++i) {
        const char *arg = argv[i];
        if (!strcmp(arg, "--help")) { puts(usage); return 0; }
        if (!strcmp(arg, "--list")) list = 1;
        else if (!strcmp(arg, "--list-types")) list = 2;
        else if (!strcmp(arg, "--list-cases")) list = 3;
        else if (!strncmp(arg, "--source=", 9) && arg[9]) source = arg + 9;
        else if (!strncmp(arg, "--match=", 8) && arg[8]) pattern = arg + 8;
        else if (!strncmp(arg, "--junit=", 8) && arg[8]) report = arg + 8;
        else if (!strncmp(arg, "--type=", 7) && arg[7]) category = arg + 7;
        else if (!strncmp(arg, "--timeout-ms=", 13)) {
            if (!number(arg+13, 1, 3600000, &timeout_ms)) goto invalid;
        } else if (!strncmp(arg, "--repeat=", 9)) {
            if (!number(arg+9, 1, 10000, &repeats)) goto invalid;
        } else if (!strncmp(arg, "--seed=", 7)) {
            if (!number(arg+7, 0, UINT32_MAX, &seed)) goto invalid;
        } else goto invalid;
    }
    if (list && report) goto invalid;

    size_t n = 0;
    for (runt_test *t = runt_tests_head; t; t = t->next)
        if (selected(t, category, pattern, source)) ++n;
    if (!n) { fprintf(stderr, "runt: no tests match '%s' (type: %s)\n", pattern, category ? category : "all"); return 2; }
    if (list) repeats = 1;
    if (n > 10000 / repeats) { fputs("runt: limit is 10000 selected executions per run\n", stderr); return 2; }
    test_result *rows = calloc(n * repeats, sizeof *rows);
    if (!rows) { perror("runt: results"); return 2; }
    size_t pos = n;
    for (runt_test *t = runt_tests_head; t; t = t->next)
        if (selected(t, category, pattern, source)) rows[--pos].test = t;
    if (list) {
        for (size_t i = 0; i < n; ++i) {
            if (list == 1) puts(rows[i].test->name);
            else if (list == 3) printf("runt-case\t%s\t%s\t%s\n", rows[i].test->category, rows[i].test->name, rows[i].test->file);
            else {
                size_t j = 0;
                while (j < i && strcmp(rows[j].test->category, rows[i].test->category)) ++j;
                if (j == i) puts(rows[i].test->category);
            }
        }
        free(rows); return 0;
    }

    int rc = 0;
    size_t passed = 0, skipped = 0;
    size_t per_iteration = n;
    n *= repeats;
    printf("TAP version 13\n1..%zu\n", n);
    for (size_t i = 0; i < n; ++i) {
        rows[i].test = rows[i % per_iteration].test;
        rows[i].iteration = 1 + (unsigned)(i / per_iteration);
        rows[i].repeats = repeats;
        rows[i].seed = (uint32_t)(seed + (rows[i].iteration - 1));
        runt_execute(&rows[i], timeout_ms);
        runt_print_tap(i + 1, &rows[i]);
        if (rows[i].kind == PASS) ++passed;
        else if (rows[i].kind == SKIP) ++skipped;
        else if (rows[i].kind == RUNNER_ERROR) rc = 2;
        else if (!rc) rc = 1;
    }
    printf("# %zu passed, %zu skipped, %zu failed, %zu total\n", passed, skipped, n - passed - skipped, n);
    if (report) {
        FILE *out = fopen(report, "w");
        if (!out) { perror(report); rc = 2; }
        else {
            int err = runt_write_junit(out, rows, n);
            if (fclose(out) || err) { perror(report); rc = 2; }
        }
    }
    free(rows);
    return rc;

invalid:
    fprintf(stderr, "usage: runt_test %s\n", usage);
    return 2;
}

int runt_run(void) { return runt_run_args(0, NULL); }
