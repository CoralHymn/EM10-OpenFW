X ?= /mnt/d/EM10-firmware/em10-fw/xbin/bin/mn10300-elf-
CC = $(X)gcc
LD = $(X)ld
OBJCOPY = $(X)objcopy
SIZE = $(X)size

BUILD_DIR = build
CFLAGS = -O0 -mno-am33 -ffreestanding -fno-builtin -fno-pic -fno-common \
	-fno-tree-loop-distribute-patterns -Wall -Wextra -Werror -Iinclude
LDFLAGS = -nostdlib -T src/link.ld -Wl,-Map,$(BUILD_DIR)/firmware.map

OBJECTS = $(BUILD_DIR)/start.o $(BUILD_DIR)/main.o
ELF = $(BUILD_DIR)/firmware.elf

.PHONY: all clean

all: $(ELF)

$(BUILD_DIR):
	mkdir -p $(BUILD_DIR)

$(BUILD_DIR)/start.o: src/start.S | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD_DIR)/main.o: src/main.c include/em10.h | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(ELF): $(OBJECTS) src/link.ld
	$(CC) $(LDFLAGS) -o $@ $(OBJECTS) -lgcc
	$(SIZE) $@

clean:
	rm -rf $(BUILD_DIR)
