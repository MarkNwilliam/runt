/*
 * ringbuf.c - fixed-size ring buffer implementation.
 */

#include "ringbuf.h"

void ringbuf_init(ringbuf *rb)
{
    rb->head = 0;
    rb->tail = 0;
    rb->count = 0;
}

size_t ringbuf_count(const ringbuf *rb)
{
    return rb->count;
}

int ringbuf_push(ringbuf *rb, unsigned char byte)
{
    if (rb->count == RINGBUF_CAPACITY) {
        return -1; /* full */
    }
    rb->data[rb->head] = byte;
    rb->head = (rb->head + 1) % RINGBUF_CAPACITY;
    rb->count++;
    return 0;
}

int ringbuf_pop(ringbuf *rb, unsigned char *out)
{
    if (rb->count == 0) {
        return -1; /* empty */
    }
    *out = rb->data[rb->tail];
    rb->tail = (rb->tail + 1) % RINGBUF_CAPACITY;
    rb->count--;
    return 0;
}

void ringbuf_clear(ringbuf *rb)
{
    rb->head = 0;
    rb->tail = 0;
    rb->count = 0;
}
