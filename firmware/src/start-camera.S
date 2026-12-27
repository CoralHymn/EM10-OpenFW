/* EM10-OpenFW 相机开发 profile 复位入口。 */

    .section .text.start,"ax"
    .global _start
    .type _start,@function

_start:
    and 0xf0ff,psw

    mov _stack_top,a0
    mov a0,sp

    mov _data_load,a0
    mov _data_start,a1
    mov _data_end,a2
1:
    cmp a2,a1
    beq 2f
    mov (a0),d0
    mov d0,(a1)
    inc4 a0
    inc4 a1
    bra 1b

2:
    mov _bss_start,a0
    mov _bss_end,a1
    clr d0
3:
    cmp a1,a0
    beq 4f
    mov d0,(a0)
    inc4 a0
    bra 3b

4:
    add -12,sp
    call _firmware_main,[],0
    add 12,sp

    mov 0x8044,a0
    mov d0,(a0)

    mov 0x8040,a0
    mov 0x8,d0
    mov d0,(a0)
5:
    bra 5b

    .size _start, .-_start
