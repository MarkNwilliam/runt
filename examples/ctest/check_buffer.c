/* Plain application tests: registered by CTest, not linked with runt. */
#include "ringbuf.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    ringbuf q;
    unsigned char byte;
    ringbuf_init(&q);
    if (!strcmp(argv[1], "empty")) return ringbuf_pop(&q, &byte) != -1;
    int count = 0;
    while (ringbuf_push(&q, 'x') == 0) ++count;
    if (count == atoi(argv[1])) return 0;
    fprintf(stderr, "expected capacity %s, observed %d\n", argv[1], count);
    return 1;
}
