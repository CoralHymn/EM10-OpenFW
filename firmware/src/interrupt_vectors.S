/* MN103S level 1 中断向量与 PSW 中断开关。 */

    .section .vectors,"ax"
    .global _irq_vector1
    .type _irq_vector1,@function
_irq_vector1:
    movm [other,d2,d3,a2,a3],(sp)
    add -12,sp
    call _timer_isr,[],0
    add 12,sp
    movm (sp),[other,d2,d3,a2,a3]
    rti
    .size _irq_vector1, .-_irq_vector1

    .text
    .global _irq_enable
    .type _irq_enable,@function
_irq_enable:
    or 0x0f00,psw
    ret [],0
    .size _irq_enable, .-_irq_enable

    .global _irq_disable
    .type _irq_disable,@function
_irq_disable:
    and 0xf7ff,psw
    ret [],0
    .size _irq_disable, .-_irq_disable
