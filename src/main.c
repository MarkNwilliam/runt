/*
 * main.c - entry point for the runt test binary on QNX.
 *
 * Returns the runner's exit code directly, so the startup script and QEMU
 * harness can check it as the process exit status.
 */

#include <runt.h>

int main(int argc, char **argv)
{
    return runt_run_args(argc, argv);
}
