/* Opt-in demonstrations: the last case must run even when all three previous
 * processes fail. SIGTERM exercises signal death without creating a core file. */
#include "runt.h"
#include <signal.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static int enabled(void)
{
    const char *s = getenv("RUNT_DEMO_FAULTS");
    return s && !strcmp(s, "1");
}

RUN_TEST_TYPE(isolation_signal, system)
{
    RUNT_SKIP_IF(!enabled(), "fault demo disabled");
    signal(SIGTERM, SIG_DFL);
    raise(SIGTERM);
}

RUN_TEST_TYPE(isolation_hang, system)
{
    RUNT_SKIP_IF(!enabled(), "fault demo disabled");
    for (;;) pause();
}

RUN_TEST_TYPE(isolation_early_exit, system)
{
    RUNT_SKIP_IF(!enabled(), "fault demo disabled");
    _exit(0);
}

RUN_TEST_TYPE(isolation_next_test_runs, system)
{
    RUNT_ASSERT_GT(getpid(), 0);
}
