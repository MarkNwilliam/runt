/* Only register these cases in a QNX build. The client's reply deadline is a
 * kernel TimerTimeout; the outer runt watchdog independently bounds the test. */
#ifdef __QNXNTO__
#include "runt.h"
#include <errno.h>
#include <pthread.h>
#include <signal.h>
#include <sys/neutrino.h>
#include <time.h>

static int channel = -1, connection = -1, started, send_rc, send_errno, reply;
static pthread_t client;
static void open_channel(runt_ctx *ctx)
{
    channel = ChannelCreate(_NTO_CHF_PRIVATE);
    RUNT_ASSERT_GE(channel, 0);
    connection = ConnectAttach(0, 0, channel, _NTO_SIDE_CHANNEL, 0);
    RUNT_ASSERT_GE(connection, 0);
}

static void close_channel(runt_ctx *ctx)
{
    (void)ctx;
    if (channel >= 0) ChannelDestroy(channel);
    if (started) pthread_join(client, NULL);
    if (connection >= 0) ConnectDetach(connection);
}

static void *send_request(void *timed)
{
    int request = 41;
    if (timed) {
        uint64_t ns = 100000000; /* relative, measured from blocking for reply */
        if (TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_REPLY, NULL, &ns, NULL) == -1) {
            send_rc = -1; send_errno = errno; return NULL;
        }
    }
    send_rc = MsgSend(connection, &request, sizeof request, &reply, sizeof reply);
    send_errno = send_rc == -1 ? errno : 0;
    return NULL;
}

static void exchange(runt_ctx *ctx, int withhold)
{
    int request = 0;
    RUNT_ASSERT_EQ(pthread_create(&client, NULL, send_request, withhold ? &channel : NULL), 0);
    started = 1;
    int rcvid = MsgReceive(channel, &request, sizeof request, NULL);
    RUNT_ASSERT_GT(rcvid, 0);
    RUNT_ASSERT_EQ(request, 41);
    if (!withhold) {
        int response = request + 1;
        RUNT_ASSERT_EQ(MsgReply(rcvid, 0, &response, sizeof response), 0);
    }
    RUNT_ASSERT_EQ(pthread_join(client, NULL), 0);
    started = 0;
    if (withhold) {
        RUNT_ASSERT_EQ(send_rc, -1);
        RUNT_ASSERT_EQ(send_errno, ETIMEDOUT);
    } else {
        RUNT_ASSERT_EQ(send_rc, 0);
        RUNT_ASSERT_EQ(reply, 42);
    }
}

RUN_TEST_FIXTURE(ipc_request_reply, qnx_ipc, open_channel, close_channel) { exchange(ctx, 0); }
RUN_TEST_FIXTURE(ipc_missing_reply_times_out, qnx_ipc, open_channel, close_channel) { exchange(ctx, 1); }
#endif
