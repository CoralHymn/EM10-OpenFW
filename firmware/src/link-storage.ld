ENTRY(_start)

MEMORY
{
    CODE (rx)  : ORIGIN = 0x7D991020, LENGTH = 0x20000
    DATA (rwx) : ORIGIN = 0xBD9B2000, LENGTH = 0x10000
    OSD (rwx)  : ORIGIN = 0xBDA00000, LENGTH = 0x85000
    PICTURE (rwx) : ORIGIN = 0xBDB00000, LENGTH = 0xBD000
}

SECTIONS
{
    .text : {
        KEEP(*(.text.start))
        *(.text .text.*)
        . = ALIGN(4);
    } > CODE

    .rodata : {
        *(.rodata .rodata.*)
        . = ALIGN(4);
    } > CODE

    .data 0xBD9B2000 : AT(0x7D9B2000) {
        _data_start = .;
        *(.data .data.* .sdata .sdata.*)
        . = ALIGN(4);
        _data_end = .;
    } > DATA
    _data_load = LOADADDR(.data);

    .bss (NOLOAD) : {
        _bss_start = .;
        *(.bss .bss.* .sbss .sbss.* COMMON)
        . = ALIGN(4);
        _boot_memory_test_start = .;
        . += 0x100;
        _boot_memory_test_end = .;
        . = ALIGN(4);
        _bss_end = .;
    } > DATA

    .osd (NOLOAD) : {
        . = ALIGN(32);
        _osd_start = .;
        . += 896 * 600;
        _osd_end = .;
    } > OSD

    .picture (NOLOAD) : {
        . = ALIGN(32);
        _picture_start = .;
        . += 1600 * 480;
        _picture_end = .;
    } > PICTURE

    .stack (NOLOAD) : {
        . = ALIGN(8);
        _stack_start = .;
        . += 0x1000;
        _stack_top = .;
    } > DATA

    /DISCARD/ : {
        *(.comment)
        *(.note*)
        *(.eh_frame*)
    }
}

ASSERT(_data_end <= 0xBD9C2000, "data 超出开发保留区")
ASSERT(_bss_end <= 0xBD9C2000, "bss 超出开发保留区")
ASSERT(_stack_top <= 0xBD9C5000, "stack 超出开发保留区")
ASSERT(_osd_end <= 0xBDA85000, "OSD 超出开发保留区")
ASSERT(_picture_end <= 0xBDBBD000, "picture 超出开发保留区")
