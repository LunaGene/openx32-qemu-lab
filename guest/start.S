/* SPDX-License-Identifier: GPL-2.0-only */
/* Bring up the pinned OpenX32 Barebox image inside QEMU only.
 * test.py checks the header and table against the open board source.
 * QEMU preloads both segments. This models the register writes, not SD I/O.
 */
.syntax unified
.arm
.section .text.start,"ax",%progbits
.global _start
_start:
    ldr r0, =0x82000424  /* first DCD entry in this Barebox build */
    mov r1, #15
1:
    ldmia r0!, {r2, r3, r4}
    cmp r2, #4
    streq r4, [r3]
    cmp r2, #1
    strbeq r4, [r3]
    subs r1, r1, #1
    bne 1b
    ldr r0, =0x82000400
    ldr pc, [r0]
    .ltorg
.section .image,"a",%progbits
.incbin "barebox-openx32-internal.img"
