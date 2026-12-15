#include "runner_internal.h"
#include <inttypes.h>
#include <string.h>

static const char *const labels[] = {"pass", "skip", "assertion", "crash", "timeout", "early-exit", "runner"};

void runt_print_tap(size_t index, const test_result *r)
{
    printf("%s %zu - %s", r->kind <= SKIP ? "ok" : "not ok", index, r->test->name);
    if (r->repeats > 1) printf(" [iteration %u/%u, seed %" PRIu32 "]", r->iteration, r->repeats, r->seed);
    if (r->kind == SKIP) fputs(" # SKIP ", stdout);
    else if (r->kind != PASS) printf("\n# %s: ", labels[r->kind]);
    if (r->kind != PASS) {
        /* A diagnostic must not create a second TAP result line. */
        for (const unsigned char *s = (const unsigned char *)r->message; *s; ++s)
            putchar(*s < 32 || *s == 127 ? ' ' : *s);
    }
    putchar('\n');
    fflush(stdout);
}

/* Test diagnostics may contain markup, controls or a truncated UTF-8 sequence.
 * Preserve valid Unicode; replace bytes XML 1.0 cannot represent. */
static void attribute(FILE *out, const char *text)
{
    const unsigned char *s = (const unsigned char *)text;
    while (*s) {
        if (*s >= 128) {
            size_t n = *s >= 0xc2 && *s <= 0xdf ? 2 : *s >= 0xe0 && *s <= 0xef ? 3 :
                       *s >= 0xf0 && *s <= 0xf4 ? 4 : 0;
            size_t i = 1;
            while (i < n && (s[i] & 0xc0) == 0x80) ++i;
            if (i != n || (*s == 0xe0 && s[1] < 0xa0) || (*s == 0xed && s[1] >= 0xa0) ||
                (*s == 0xf0 && s[1] < 0x90) || (*s == 0xf4 && s[1] >= 0x90) ||
                (*s == 0xef && s[1] == 0xbf && s[2] >= 0xbe)) {
                fputs("&#xfffd;", out); ++s;
            } else { fwrite(s, 1, n, out); s += n; }
            continue;
        }
        switch (*s) {
        case '&': fputs("&amp;", out); break;
        case '<': fputs("&lt;", out); break;
        case '>': fputs("&gt;", out); break;
        case '"': fputs("&quot;", out); break;
        case '\n': fputs("&#10;", out); break;
        case '\r': fputs("&#13;", out); break;
        case '\t': fputs("&#9;", out); break;
        default: if (*s < 32) fputs("&#xfffd;", out); else fputc(*s, out);
        }
        ++s;
    }
}

static void seconds(FILE *out, int64_t ms)
{
    fprintf(out, "%lld.%03d", (long long)(ms / 1000), (int)(ms % 1000));
}

int runt_write_junit(FILE *out, const test_result *rows, size_t count)
{
    size_t failures = 0, errors = 0, skipped = 0;
    int64_t total_ms = 0;
    for (size_t i = 0; i < count; ++i) {
        failures += rows[i].kind == ASSERTION;
        errors += rows[i].kind > ASSERTION;
        skipped += rows[i].kind == SKIP;
        total_ms += rows[i].elapsed_ms;
    }
    fprintf(out, "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
            "<testsuite name=\"runt\" tests=\"%zu\" failures=\"%zu\" errors=\"%zu\" skipped=\"%zu\" time=\"",
            count, failures, errors, skipped);
    seconds(out, total_ms); fputs("\">\n", out);
    for (size_t i = 0; i < count; ++i) {
        const test_result *r = &rows[i];
        fputs("  <testcase classname=\"", out); attribute(out, r->test->file);
        fputs("\" name=\"", out); attribute(out, r->test->name);
        if (r->repeats > 1) fprintf(out, " [%u]", r->iteration);
        fputs("\" runt-name=\"", out); attribute(out, r->test->name);
        fputs("\" runt-type=\"", out); attribute(out, r->test->category);
        fprintf(out, "\" runt-iteration=\"%u\" runt-seed=\"%" PRIu32, r->iteration, r->seed);
        fputs("\" time=\"", out); seconds(out, r->elapsed_ms);
        if (r->kind == PASS) { fputs("\"/>\n", out); continue; }
        const char *tag = r->kind == SKIP ? "skipped" : r->kind == ASSERTION ? "failure" : "error";
        fprintf(out, "\"><%s type=\"%s\" message=\"", tag, labels[r->kind]);
        attribute(out, r->message); fputs("\"/></testcase>\n", out);
    }
    fputs("</testsuite>\n", out);
    return ferror(out) ? -1 : 0;
}
