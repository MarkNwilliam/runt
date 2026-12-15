# Makefile - build the runt test binary.
#
# Two modes:
#   * QNX (default when qcc is on PATH): cross/link against QNX 8.0.
#   * Host (CC=cc): build the same sources with a desktop compiler for a fast
#     smoke test without QEMU. Run `make host` for this.
#
# The QNX build produces `runt_test`, a dynamically linked x86_64 QNX binary
# that is copied into the QEMU image by scripts/run_qemu.sh.

ifeq ($(origin CC),default)
CC := $(if $(QNX_HOST),$(QNX_HOST)/usr/bin/qcc,cc)
endif
CFLAGS  ?= -Wall -Wextra -O2 -g
CPPFLAGS += -Iinclude
LDLIBS += -lm

# Sources for the library under test plus the runner and the tests.
LIB_SRC  := src/runt.c src/assertions.c src/isolate.c src/report.c src/ringbuf.c
TEST_SRC := tests/test_runt.c tests/test_ringbuf.c tests/test_isolation.c tests/test_workloads.c tests/test_qnx_ipc.c
MAIN_SRC := src/main.c

OBJ := $(LIB_SRC:.c=.o) $(TEST_SRC:.c=.o) $(MAIN_SRC:.c=.o)

BIN := runt_test

.PHONY: all host clean check

all: $(BIN)

# Separate host artifact: a workflow never accidentally runs the last QNX ELF.
build/runt-host build/runt-qnx: $(LIB_SRC) $(TEST_SRC) $(MAIN_SRC) include/runt.h include/ringbuf.h src/runner_internal.h
	mkdir -p build
	$(CC) $(CPPFLAGS) $(CFLAGS) $(LDFLAGS) -o $@ $(LIB_SRC) $(TEST_SRC) $(MAIN_SRC) $(LDLIBS)

$(BIN): $(OBJ)
	$(CC) $(CFLAGS) $(LDFLAGS) -o $@ $(OBJ) $(LDLIBS)

%.o: %.c include/runt.h src/runner_internal.h
	$(CC) $(CPPFLAGS) $(CFLAGS) -c -o $@ $<

runt_check_cases: $(filter-out src/ringbuf.o,$(LIB_SRC:.c=.o)) src/main.o tests/check_cases.o
	$(CC) $(CFLAGS) $(LDFLAGS) -o $@ $^ $(LDLIBS)

check: host
	$(MAKE) CC=cc runt_check_cases
	python3 tests/check_cli.py
	python3 tests/check_workflow.py
	python3 tests/check_dashboard.py
	python3 tests/check_adapters.py

# Host smoke test: build with a normal desktop compiler and run natively.
host:
	$(MAKE) clean
	$(MAKE) CC=cc all
	./$(BIN)

clean:
	rm -f $(OBJ) $(BIN) tests/check_cases.o runt_check_cases
