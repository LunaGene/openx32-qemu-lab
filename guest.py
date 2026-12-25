# SPDX-License-Identifier: GPL-2.0-only
"""Build isolated RAM diagnostics and a startup harness for OpenX32 Barebox."""
from pathlib import Path
import re
import struct
import subprocess

ROOT = Path(__file__).resolve().parent
GUEST = ROOT / "guest"
OUT = ROOT / "build"
BB = OUT / "barebox"
IMAGES = OUT / "bb/images"
DCD = BB / "arch/arm/boards/openx32/flash-header-openx32.imxcfg"


def ram_header():
    """Use the upstream function bodies at build time. Fail on source drift."""
    fields = {
        "include/mach/imx/esdctl.h": [
            "IMX_ESDCTL0", "IMX_ESDCTL1", "ESDCTL0_SDE",
            "ESDCTL0_DSIZ_MASK", "ESDCTL0_DSIZ_31_0"],
        "include/mach/imx/imx25-regs.h": [
            "MX25_ESDCTL_BASE_ADDR", "MX25_CSD0_BASE_ADDR", "MX25_CSD1_BASE_ADDR"],
        "include/linux/sizes.h": ["SZ_256M", "SZ_64M"],
    }
    lines = ["/* SPDX-License-Identifier: GPL-2.0-only */",
             "/* Copyright 2012 Sascha Hauer, Pengutronix. From OpenX32 Barebox. */"]
    for path, names in fields.items():
        text = (BB / path).read_text()
        for name in names:
            lines.append(re.search(r"^#define\s+" + name + r"\s+[^\n]*", text, re.M)[0])
    for index, addr in enumerate(("0xB8001000", "0xB8001008")):
        values = re.findall(r"^wm\s+32\s+" + addr + r"\s+(0x[\da-f]+)",
                            DCD.read_text(), re.M | re.I)
        lines.append(f"#define DCD_FINAL_CS{index} {values[-1]}")
    sizing = "arch/arm/mach-imx/esdctl.c"
    for path, pattern in [
        ("include/memory.h", "static inline u64 memory_sdram_size"),
        (sizing, "static inline unsigned long imx_v2_sdram_size"),
        (sizing, r"static void\s+upper_or_coalesced_range"),
        (sizing, "void __noreturn imx25_barebox_entry"),
    ]:
        text = (BB / path).read_text()
        lines.append(f"/* {path} */")
        lines.append(re.search("^" + pattern + r"[^{}]+\{.*?^\}", text, re.M | re.S)[0])
    (OUT / "ramcalc.h").write_text("\n".join(lines) + "\n")


def check_dcd():
    data = (IMAGES / "barebox-openx32-internal.img").read_bytes()
    if data[4096:] != (IMAGES / "barebox-openx32.img").read_bytes():
        raise ValueError("Unexpected Barebox payload or offset")
    header = struct.unpack_from("<9I", data, 0x400)
    if header != (0x82001000, 0xb1, 0, 0x82000414, 0, 0x8200041c,
                  0x82000000, 0xb17219e9, 15 * 12):
        raise ValueError("Unexpected OpenX32 header")
    records = list(struct.iter_unpack("<3I", data[0x424:0x424 + 15 * 12]))
    fields = re.findall(r"^wm\s+(\d+)\s+(0x\w+)\s+(0x\w+)", DCD.read_text(), re.M)
    expected = [(int(w) // 8, int(a, 16), int(v, 16)) for w, a, v in fields]
    if records != expected:
        raise ValueError("DCD table differs from the pinned board source")


def build():
    ram_header()
    check_dcd()
    cc = ["arm-none-eabi-gcc", "-mcpu=arm926ej-s", "-marm", "-nostdlib",
          "-ffreestanding", "-fno-builtin", "-O2"]
    subprocess.run(cc + ["-I", OUT, "-T", GUEST / "arm.ld", GUEST / "ramcheck.c",
                        "-o", OUT / "ramcheck.elf"], check=True)
    subprocess.run(cc + ["-T", GUEST / "start.ld", GUEST / "start.S",
                        "-o", OUT / "start.elf"], cwd=IMAGES, check=True)
    print("Verified 15 Compact DCD records and identical Barebox payloads.")
