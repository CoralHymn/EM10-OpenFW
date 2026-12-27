X ?= /mnt/d/EM10-firmware/em10-fw/xbin/bin/mn10300-elf-
CC = $(X)gcc
LD = $(X)ld
OBJCOPY = $(X)objcopy
SIZE = $(X)size

BUILD_DIR = build
PROFILE ?= selftest
CFLAGS = -O0 -mno-am33 -ffreestanding -fno-builtin -fno-pic -fno-common \
	-fno-tree-loop-distribute-patterns -Wall -Wextra -Werror -Iinclude
CFLAGS += -DEM10_VERSION='"0.1.0-dev"' -DEM10_PROFILE_NAME='"$(PROFILE)"'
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
else ifeq ($(PROFILE),storage)
CFLAGS += -DEM10_STORAGE_PROFILE
LINKER_SCRIPT = src/link-storage.ld
PROFILE_OBJECTS = $(BUILD_DIR)/storage_main.o $(BUILD_DIR)/block_device.o \
	$(BUILD_DIR)/fat32.o $(BUILD_DIR)/capture.o $(BUILD_DIR)/text.o \
	$(BUILD_DIR)/sd_controller.o $(BUILD_DIR)/hardware.o
else ifeq ($(PROFILE),hardware)
CFLAGS += -DEM10_HARDWARE_PROFILE
LINKER_SCRIPT = src/link-storage.ld
PROFILE_OBJECTS = $(BUILD_DIR)/hardware_main.o $(BUILD_DIR)/hardware.o \
	$(BUILD_DIR)/sd_controller.o $(BUILD_DIR)/usb.o $(BUILD_DIR)/wifi.o \
	$(BUILD_DIR)/nand_controller.o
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

$(BUILD_DIR)/storage_main.o: src/storage_main.c include/fat32.h include/block_device.h \
	include/capture.h include/text.h include/sd_controller.h include/hardware.h | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD_DIR)/block_device.o: src/block_device.c include/block_device.h | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD_DIR)/fat32.o: src/fat32.c include/fat32.h include/block_device.h | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD_DIR)/capture.o: src/capture.c include/capture.h | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD_DIR)/text.o: src/text.c include/text.h include/camera.h | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD_DIR)/hardware_main.o: src/hardware_main.c include/hardware.h | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD_DIR)/hardware.o: src/hardware.c include/hardware.h include/hardware_internal.h | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD_DIR)/sd_controller.o: src/sd_controller.c include/sd_controller.h include/hardware.h | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD_DIR)/usb.o: src/usb.c include/usb.h include/hardware.h | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD_DIR)/wifi.o: src/wifi.c include/wifi.h include/hardware.h | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD_DIR)/nand_controller.o: src/nand_controller.c include/nand_controller.h include/hardware.h | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(ELF): $(OBJECTS) $(LINKER_SCRIPT)
	$(CC) $(LDFLAGS) -o $@ $(OBJECTS) -lgcc
	$(SIZE) $@

clean:
	rm -rf $(BUILD_DIR)
