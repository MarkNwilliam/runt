/* Only the parent owns the suite state. A successful exit alone isn't a pass:
 * the child must have sent a complete result. Even exit(0) in a test is caught. */
#include "runner_internal.h"
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <signal.h>
#include <stdarg.h>
#include <string.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

struct packet { enum outcome kind; char message[480]; };
struct runt_ctx {
    int writer; uint32_t seed; unsigned iteration;
    runt_test_fn teardown;
    struct packet result;
};
uint32_t runt_seed(const runt_ctx *ctx) { return ctx->seed; }
unsigned runt_iteration(const runt_ctx *ctx) { return ctx->iteration; }
/* One atomic write fits in an empty pipe, so the parent can reap first. */
_Static_assert(sizeof(struct packet) <= _POSIX_PIPE_BUF, "result must fit in a pipe write");

static void finish(runt_ctx *ctx, enum outcome kind, const char *text)
{
    /* A teardown assertion can turn a pass or skip red, but cannot erase a
     * primary failure. Clear the hook before calling it: it runs at most once. */
    if (ctx->result.kind == PASS || (ctx->result.kind == SKIP && kind == ASSERTION)) {
        ctx->result.kind = kind;
        snprintf(ctx->result.message, sizeof ctx->result.message, "%s", text ? text : "");
    }
    runt_test_fn cleanup = ctx->teardown;
    ctx->teardown = NULL;
    if (cleanup) cleanup(ctx);
    fflush(stdout);
    ssize_t n;
    do { n = write(ctx->writer, &ctx->result, sizeof ctx->result); } while (n < 0 && errno == EINTR);
    _exit(n == sizeof ctx->result ? 0 : 2);
}

void runt_fail(runt_ctx *ctx, const char *file, int line, const char *fmt, ...)
{
    char text[480];
    int prefix = snprintf(text, sizeof text, "%s:%d: ", file, line);
    if (prefix >= 0 && (size_t)prefix < sizeof text) {
        va_list ap;
        va_start(ap, fmt);
        vsnprintf(text + prefix, sizeof text - prefix, fmt, ap);
        va_end(ap);
    }
    finish(ctx, ASSERTION, text);
}

void runt_skip(runt_ctx *ctx, const char *reason) { finish(ctx, SKIP, reason); }

static int64_t now_ms(void)
{
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) return -1;
    return (int64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

static void system_error(test_result *r, const char *call)
{
    r->kind = RUNNER_ERROR;
    snprintf(r->message, sizeof r->message, "%s: %s", call, strerror(errno));
}

static void stop_child(pid_t pid)
{
    kill(pid, SIGKILL);
    while (waitpid(pid, NULL, 0) < 0 && errno == EINTR) { }
}

void runt_execute(test_result *r, unsigned timeout_ms)
{
    int fd[2], status;
    int64_t start = now_ms();
    if (start < 0) { system_error(r, "clock_gettime"); return; }
    if (pipe(fd) < 0) { system_error(r, "pipe"); return; }
    /* Never block on a stray writer inherited by a grandchild. */
    if (fcntl(fd[0], F_SETFL, O_NONBLOCK) < 0 || fcntl(fd[1], F_SETFD, FD_CLOEXEC) < 0) {
        system_error(r, "fcntl"); close(fd[0]); close(fd[1]); return;
    }
    fflush(stdout);
    pid_t pid = fork();
    if (pid == 0) {
        runt_ctx ctx = { .writer=fd[1], .seed=r->seed, .iteration=r->iteration, .teardown=r->test->teardown };
        close(fd[0]);
        /* Reserve stdout for the parent's TAP stream. */
        if (dup2(STDERR_FILENO, STDOUT_FILENO) < 0) _exit(2);
        if (r->test->setup) r->test->setup(&ctx);
        r->test->fn(&ctx);
        finish(&ctx, PASS, "");
    }
    if (pid < 0) system_error(r, "fork");
    close(fd[1]);
    if (pid < 0) { close(fd[0]); return; }

    for (;;) {
        pid_t done = waitpid(pid, &status, WNOHANG);
        if (done < 0 && errno == EINTR) continue;
        if (done < 0) { system_error(r, "waitpid"); break; }
        int64_t now = now_ms();
        if (now < 0) {
            system_error(r, "clock_gettime");
            if (!done) stop_child(pid);
            break;
        }
        r->elapsed_ms = now - start;
        if (done == pid) {
            if (WIFSIGNALED(status)) {
                r->kind = CRASH;
                snprintf(r->message, sizeof r->message, "terminated by signal %d", WTERMSIG(status));
            } else {
                struct packet p;
                ssize_t n;
                do { n = read(fd[0], &p, sizeof p); } while (n < 0 && errno == EINTR);
                if (WIFEXITED(status) && WEXITSTATUS(status) == 0 && n == sizeof p &&
                    (p.kind == PASS || p.kind == SKIP || p.kind == ASSERTION)) {
                    r->kind = p.kind;
                    snprintf(r->message, sizeof r->message, "%.*s", (int)sizeof p.message - 1, p.message);
                } else {
                    r->kind = EARLY_EXIT;
                    snprintf(r->message, sizeof r->message, "exited without a result (status %d)",
                             WIFEXITED(status) ? WEXITSTATUS(status) : -1);
                }
            }
            break;
        }
        if (r->elapsed_ms >= timeout_ms) {
            stop_child(pid);
            r->kind = TIMEOUT;
            snprintf(r->message, sizeof r->message, "exceeded %u ms deadline", timeout_ms);
            break;
        }
        const struct timespec tick = {0, 1000000};
        nanosleep(&tick, NULL);
    }
    close(fd[0]);
}
