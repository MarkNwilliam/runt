/*
 * ringbuf.h - a fixed-size ring buffer used as the "code under test".
 *
 * This exists so the demo runner has a realistic, non-trivial target with a
 * mix of passing and deliberately-failing tests. It is plain C with no QNX
 * dependencies, but it is compiled with the QNX toolchain and run on QNX.
 */

#ifndef RINGBUF_H
#define RINGBUF_H

#include <stddef.h>

#define RINGBUF_CAPACITY 8

typedef struct {
    unsigned char data[RINGBUF_CAPACITY];
    size_t head;   /* next write position */
    size_t tail;   /* next read position */
    size_t count;  /* number of bytes currently stored */
} ringbuf;

void   ringbuf_init(ringbuf *rb);
size_t ringbuf_count(const ringbuf *rb);
int    ringbuf_push(ringbuf *rb, unsigned char byte); /* 0 ok, -1 full */
int    ringbuf_pop(ringbuf *rb, unsigned char *out);  /* 0 ok, -1 empty */
void   ringbuf_clear(ringbuf *rb);

#endif /* RINGBUF_H */
