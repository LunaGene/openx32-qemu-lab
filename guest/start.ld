/* SPDX-License-Identifier: GPL-2.0-only */
ENTRY(_start)
SECTIONS {
    . = 0x78000000;
    .text : { *(.text.start) }
    . = 0x82000000;
    .image : { *(.image) }
}
