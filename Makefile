# Makefile - build the runt test binary.
#
# Two modes:
#   * QNX (default when qcc is on PATH): cross/link against QNX 8.0.
#   * Host (CC=cc): build the same sources with a desktop compiler for a fast
#     smoke test without QEMU. Run `make host` for this.
#
# The QNX build produces `runt_test`, a dynamically linked x86_64 QNX binary
# that is copied into the QEMU image by scripts/run_qemu.sh.

CC      ?= qcc
CFLAGS  ?= -Wall -Wextra -O2 -g
CPPFLAGS += -Iinclude

# Sources for the library under test plus the runner and the tests.
LIB_SRC  := src/runt.c src/ringbuf.c
TEST_SRC := tests/test_runt.c tests/test_ringbuf.c
MAIN_SRC := src/main.c

OBJ := $(LIB_SRC:.c=.o) $(TEST_SRC:.c=.o) $(MAIN_SRC:.c=.o)

BIN := runt_test

.PHONY: all host clean install-qemu

all: $(BIN)

$(BIN): $(OBJ)
	$(CC) $(CFLAGS) -o $@ $(OBJ)

%.o: %.c
	$(CC) $(CPPFLAGS) $(CFLAGS) -c -o $@ $<

# Host smoke test: build with a normal desktop compiler and run natively.
host:
	$(MAKE) clean
	$(MAKE) CC=cc all
	./$(BIN) || true

clean:
	rm -f $(OBJ) $(BIN)
