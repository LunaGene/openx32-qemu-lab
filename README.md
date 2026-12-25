# OpenX32 Barebox on QEMU

This lab gets the [OpenMixerProject Barebox port](https://github.com/OpenMixerProject/barebox/tree/617b42fc8ccf08004742ce1dc1f54522dbd447f8/arch/arm/boards/openx32) to a serial prompt on an ARM926 with 64 MiB of RAM. It also tests USB mass storage with a generated text file. You can run it without a mixer or vendor firmware.

The patch adds one experimental QEMU machine, `x32-compact-lab`. The existing `imx25-pdk` machine remains available as a control.

## What changed

The [i.MX25 board](https://github.com/qemu/qemu/blob/v11.2.0/hw/arm/imx25_pdk.c#L37-L49) maps SDRAM but leaves its controller unmapped. The [OpenX32 entry point](https://github.com/OpenMixerProject/barebox/blob/617b42fc8ccf08004742ce1dc1f54522dbd447f8/arch/arm/boards/openx32/lowlevel.c#L14-L25) calls the [early RAM calculation](https://github.com/OpenMixerProject/barebox/blob/617b42fc8ccf08004742ce1dc1f54522dbd447f8/arch/arm/mach-imx/esdctl.c#L80-L100). That calculation skips a bank when its enable bit is clear. Mapping 64 MiB with `-m 64M` alone left both control words reading zero in this test.

| Same ARM diagnostic in QEMU 11.2.0 | First bank control | Second bank control | Early size |
|---|---|---|---|
| imx25-pdk | 0x00000000 | 0 | 0 MiB |
| x32-compact-lab | 0x82216080 | 0 | 64 MiB |

The new machine exposes five 32-bit registers starting at `0xb8001000`. Reset restores the [Compact board settings](https://github.com/OpenMixerProject/barebox/blob/617b42fc8ccf08004742ce1dc1f54522dbd447f8/arch/arm/boards/openx32/flash-header-openx32.imxcfg#L6-L25) after initialization. Readback and reset are tested. The memory size stays fixed. The model omits DDR timing, electrical behavior and bank remapping.

The [later board fixup](https://github.com/OpenMixerProject/barebox/blob/617b42fc8ccf08004742ce1dc1f54522dbd447f8/arch/arm/boards/openx32/board.c#L17-L22) registers 64 MiB separately. That is why the test measures early sizing with the original functions as well as checking the final memory map.

## Reproduce

Tested with Alpine Linux 3.23.8 on x86-64 and arm-none-eabi-gcc 15.2. Use a Linux filesystem in a path without spaces. On Alpine these are the build dependencies.

```sh
apk add build-base bash ninja flex bison perl python3 meson py3-pip py3-packaging \
    python3-dev glib-dev pixman-dev dtc-dev zlib-dev linux-headers pkgconf xz \
    tar gzip file coreutils git diffutils patch openssl-dev elfutils-dev \
    util-linux-dev bc gcc-arm-none-eabi binutils-arm-none-eabi libusb-dev \
    lz4 lzop py3-wheel py3-yaml curl ca-certificates
```

Run from the project root as a regular user. The build script downloads two pinned archives, checks their SHA-256 digests and builds everything under `build/`. For an offline build, place the matching archives at `build/qemu.tar.xz` and `build/barebox.tar.gz` first. GitHub can regenerate source archives. If a checksum changes, verify the source before proceeding.

```sh
sh build.sh
python3 test.py
```

The test compiles four RAM sizing functions directly from the pinned source. Only this small local diagnostic uses QEMU semihosting. The full Barebox run uses the serial console, with networking disconnected.

The startup harness checks all 15 Device Configuration Data records against the OpenX32 source. QEMU preloads the open Barebox image into emulated memory. A short ARM program replays the register and memory writes and enters Barebox. This exercises the initialization table without modeling the chip's boot ROM or reading it from SD.

The guest scans USB once before the test inserts a read-only FAT16 image on `usb-bus.1`. A second scan finds `disk0`. In our test, attaching the drive before the first scan only showed the host controller. The script checks the readback of an 8 KiB text file and verifies the whole disk image is unchanged.

Expected final lines

```text
PASS read-only USB backing unchanged
PASS OpenX32 Barebox and 8192-byte USB read
```

### Interactive shell

After the test, run the following command and press Enter at the autoboot countdown. Type `iomem` to see the map. Use Ctrl-C to exit QEMU.

```sh
build/arm/qemu-system-arm -M x32-compact-lab -m 64M -nodefaults \
    -nic none -display none -monitor none -serial stdio -kernel build/start.elf
```

To isolate the register change, use `-kernel build/bb/images/barebox-openx32.img` directly with each machine. In a three-second observation with this same unwrapped image, the PDK emitted no serial output and the Compact reached the autoboot countdown. Timing may vary by host.

## Scope and credits

Expect warnings about PWM clocks, the absent saved environment, console selection and the missing Linux kernel at `/sd/zImage`. The test stops at the Barebox prompt. The inherited PDK tolerates accesses to unmapped devices. A working serial console only establishes the paths tested here. Display, surface controls, DSPs, audio and vendor software remain outside this test.

Thanks to [OpenMixerProject](https://github.com/OpenMixerProject/OpenX32), the Barebox contributors and QEMU developers. The register settings and board port come from their published work. This independent experiment focuses on early board startup, separate from the project's [control surface emulator effort](https://github.com/OpenMixerProject/Ticketsystem/issues/6). AI tools assisted with implementation and testing.

The QEMU patch is GPL-2.0-or-later. The test harness and scripts are GPL-2.0-only. See [LICENSE](LICENSE). Downloaded projects retain their own licenses. No compiled firmware or guest disk is included.
