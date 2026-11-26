CC      = clang
CFLAGS  = -std=c11 -O2 -Wall -Wextra -Iinclude

UNAME_S := $(shell uname -s)
ifeq ($(UNAME_S),Darwin)
  PICO_LIB_DIR ?= /Applications/PicoScope 7 T&M.app/Contents/Resources
  ARCH_FLAGS   := -arch x86_64
  LDFLAGS      := -L"$(PICO_LIB_DIR)" -lps2000 -Wl,-rpath,"$(PICO_LIB_DIR)" -lm
else
  PICO_LIB_DIR ?= /opt/picoscope/lib
  ARCH_FLAGS   :=
  LDFLAGS      := -L"$(PICO_LIB_DIR)" -lps2000 -Wl,-rpath,"$(PICO_LIB_DIR)" -lm
endif

BUILD_DIR = build
LIB_OBJ   = $(BUILD_DIR)/ps2000_easy.o
LIB_A     = $(BUILD_DIR)/libps2000_easy.a

EXAMPLES  = $(BUILD_DIR)/01_device_info \
            $(BUILD_DIR)/02_block_capture \
            $(BUILD_DIR)/03_siggen_awg \
            $(BUILD_DIR)/04_loopback_test

.PHONY: all clean

all: $(LIB_A) $(EXAMPLES)

$(BUILD_DIR):
	mkdir -p $(BUILD_DIR)

$(LIB_OBJ): src/ps2000_easy.c include/ps2000_api.h include/ps2000_easy.h | $(BUILD_DIR)
	$(CC) $(ARCH_FLAGS) $(CFLAGS) -c $< -o $@

$(LIB_A): $(LIB_OBJ)
	ar rcs $@ $^

$(BUILD_DIR)/%: examples/%.c $(LIB_A)
	$(CC) $(ARCH_FLAGS) $(CFLAGS) $< $(LIB_A) $(LDFLAGS) -o $@
ifeq ($(UNAME_S),Darwin)
	install_name_tool -change libps2000.2.dylib "$(PICO_LIB_DIR)/libps2000.2.dylib" $@
endif

clean:
	rm -rf $(BUILD_DIR)
