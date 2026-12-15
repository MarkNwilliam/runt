#include "runt.h"
#include <math.h>
#include <string.h>

void runt_assert_streq(runt_ctx *ctx, const char *file, int line,
                       const char *a, const char *b, const char *ae, const char *be)
{
    if (a != b && (!a || !b || strcmp(a, b) != 0))
        runt_fail(ctx, file, line, "%s == %s (got \"%s\", want \"%s\")",
                  ae, be, a ? a : "(null)", b ? b : "(null)");
}

void runt_assert_near(runt_ctx *ctx, const char *file, int line,
                      double a, double b, double tol)
{
    if (!isfinite(tol) || tol < 0 || !(a == b || fabs(a - b) <= tol))
        runt_fail(ctx, file, line, "%.17g not within %.17g of %.17g", a, tol, b);
}

void runt_assert_memeq(runt_ctx *ctx, const char *file, int line,
                       const void *a, const void *b, size_t n)
{
    const unsigned char *left = a, *right = b;
    if (n && (!left || !right)) runt_fail(ctx, file, line, "null buffer for %zu bytes", n);
    for (size_t i = 0; i < n; ++i)
        if (left[i] != right[i])
            runt_fail(ctx, file, line, "byte %zu differs (got %#x, want %#x)",
                      i, (unsigned)left[i], (unsigned)right[i]);
}

void runt_assert_contains(runt_ctx *ctx, const char *file, int line, const char *s, const char *part)
{
    if (!s || !part || !strstr(s, part))
        runt_fail(ctx, file, line, "\"%s\" does not contain \"%s\"", s ? s : "(null)", part ? part : "(null)");
}
