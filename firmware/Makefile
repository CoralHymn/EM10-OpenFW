X ?= /mnt/d/EM10-firmware/em10-fw/xbin/bin/mn10300-elf-
CC = $(X)gcc
LD = $(X)ld
OBJCOPY = $(X)objcopy
SIZE = $(X)size

BUILD_DIR = build
PROFILE ?= selftest
CFLAGS = -O0 -mno-am33 -ffreestanding -fno-builtin -fno-pic -fno-common \
	-fno-tree-loop-distribute-patterns -Wall -Wextra -Werror -Iinclude
LINKER_SCRIPT = src/link.ld
OBJECTS = $(BUILD_DIR)/start.o $(BUILD_DIR)/main.o

ifeq ($(PROFILE),camera)
CFLAGS += -DEM10_CAMERA_PROFILE -DEM10_VERSION='"0.0.2-dev"'
LINKER_SCRIPT = src/link-camera.ld
OBJECTS = $(BUILD_DIR)/start-camera.o $(BUILD_DIR)/main.o $(BUILD_DIR)/camera_main.o
else ifeq ($(PROFILE),interrupt)
CFLAGS += -DEM10_INTERRUPT_PROFILE -DEM10_VERSION='"0.0.2-dev"'
LINKER_SCRIPT = src/link-interrupt.ld
OBJECTS = $(BUILD_DIR)/start-interrupt.o $(BUILD_DIR)/main.o $(BUILD_DIR)/interrupt_main.o $(BUILD_DIR)/interrupt_vectors.o
else ifneq ($(PROFILE),selftest)
$(error 未知 PROFILE $(PROFILE))
endif

LDFLAGS = -nostdlib -T $(LINKER_SCRIPT) -Wl,-Map,$(BUILD_DIR)/firmware.map
ELF = $(BUILD_DIR)/firmware.elf

.PHONY: all clean

all: $(ELF)

$(BUILD_DIR):
	mkdir -p $(BUILD_DIR)

$(BUILD_DIR)/start.o: src/start.S | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD_DIR)/start-camera.o: src/start-camera.S | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD_DIR)/start-interrupt.o: src/start-interrupt.S | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD_DIR)/main.o: src/main.c include/em10.h | $(BUILD_DIR)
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
