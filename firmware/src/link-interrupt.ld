ENTRY(_start)

MEMORY
{
    CODE (rx)  : ORIGIN = 0x7D991020, LENGTH = 0x10000
    DATA (rwx) : ORIGIN = 0xBD993000, LENGTH = 0x4000
}

SECTIONS
{
    .vectors 0x7D992000 : {
        KEEP(*(.vectors))
    } > CODE

    .text : {
        KEEP(*(.text.start))
        *(.text .text.*)
        . = ALIGN(4);
    } > CODE

    .rodata : {
        *(.rodata .rodata.*)
        . = ALIGN(4);
    } > CODE

    .data 0xBD993000 : AT(0x7D993000) {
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

ASSERT(_data_end <= 0xBD994000, "data 超出开发保留区")
ASSERT(_bss_end <= 0xBD994000, "bss 超出开发保留区")
ASSERT(_stack_top <= 0xBD997000, "stack 超出开发保留区")
