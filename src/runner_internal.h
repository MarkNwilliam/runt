#ifndef RUNNER_INTERNAL_H
#define RUNNER_INTERNAL_H

#include "runt.h"
#include <stdio.h>

enum outcome { PASS, SKIP, ASSERTION, CRASH, TIMEOUT, EARLY_EXIT, RUNNER_ERROR };
typedef struct {
    const runt_test *test;
    enum outcome kind;
    char message[480];
    int64_t elapsed_ms;
    unsigned iteration, repeats;
    uint32_t seed;
} test_result;

void runt_execute(test_result *r, unsigned timeout_ms);
void runt_print_tap(size_t index, const test_result *r);
int runt_write_junit(FILE *out, const test_result *rows, size_t count);

#endif
