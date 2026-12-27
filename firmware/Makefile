X ?= /mnt/d/EM10-firmware/em10-fw/xbin/bin/mn10300-elf-
CC = $(X)gcc
LD = $(X)ld
OBJCOPY = $(X)objcopy
SIZE = $(X)size

BUILD_DIR = build
PROFILE ?= selftest
CFLAGS = -O0 -mno-am33 -ffreestanding -fno-builtin -fno-pic -fno-common \
	-fno-tree-loop-distribute-patterns -Wall -Wextra -Werror -Iinclude
CFLAGS += -DEM10_VERSION='"0.0.2-dev"' -DEM10_PROFILE_NAME='"$(PROFILE)"'
LINKER_SCRIPT = src/link.ld
COMMON_OBJECTS = $(BUILD_DIR)/start.o $(BUILD_DIR)/main.o $(BUILD_DIR)/boot.o
PROFILE_OBJECTS =

ifeq ($(PROFILE),camera)
CFLAGS += -DEM10_CAMERA_PROFILE
LINKER_SCRIPT = src/link-camera.ld
PROFILE_OBJECTS = $(BUILD_DIR)/camera_main.o
else ifeq ($(PROFILE),interrupt)
CFLAGS += -DEM10_INTERRUPT_PROFILE
LINKER_SCRIPT = src/link-interrupt.ld
PROFILE_OBJECTS = $(BUILD_DIR)/interrupt_main.o $(BUILD_DIR)/interrupt_vectors.o
else ifeq ($(PROFILE),boot)
CFLAGS += -DEM10_BOOT_PROFILE -DEM10_SELFTEST_PROFILE
else ifneq ($(PROFILE),selftest)
$(error 未知 PROFILE $(PROFILE))
endif

OBJECTS = $(COMMON_OBJECTS) $(PROFILE_OBJECTS)
LDFLAGS = -nostdlib -T $(LINKER_SCRIPT) -Wl,-Map,$(BUILD_DIR)/firmware.map
ELF = $(BUILD_DIR)/firmware.elf

.PHONY: all clean

all: $(ELF)

$(BUILD_DIR):
	mkdir -p $(BUILD_DIR)

$(BUILD_DIR)/start.o: src/start.S | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD_DIR)/main.o: src/main.c include/em10.h | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD_DIR)/boot.o: src/boot.c include/boot.h include/em10.h | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD_DIR)/camera_main.o: src/camera_main.c include/camera.h include/em10.h | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD_DIR)/interrupt_main.o: src/interrupt_main.c include/interrupt.h include/em10.h | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD_DIR)/interrupt_vectors.o: src/interrupt_vectors.S | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(ELF): $(OBJECTS) $(LINKER_SCRIPT)
	$(CC) $(LDFLAGS) -o $@ $(OBJECTS) -lgcc
	$(SIZE) $@

clean:
	rm -rf $(BUILD_DIR)
