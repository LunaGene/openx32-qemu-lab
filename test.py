# SPDX-License-Identifier: GPL-2.0-only
"""Run the Compact QEMU lab on Linux using the pinned, local Barebox build."""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import select
import socket
import struct
import subprocess as sp
import tempfile
import time

import guest

OUT = guest.OUT
QEMU = OUT / "arm/qemu-system-arm"
BOARD = "x32-compact-lab"
COMMON = ["-nodefaults", "-nic", "none", "-display", "none", "-monitor", "none"]
PROMPT = b"Behringer X32 - OpenX32:/ "
ANSI = re.compile(rb"\x1b\[[0-9;?]*[a-zA-Z]")


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def control_tests():
    bad = sp.run([QEMU, "-M", BOARD, *COMMON, "-m", "32M"],
                 timeout=5, capture_output=True)
    require(bad.returncode and b"requires exactly 64 MiB" in bad.stderr,
            "Wrong RAM size was not rejected")
    for board, expected in [("imx25-pdk", 0), (BOARD, 64)]:
        # The only guest with semihosting is our own small RAM diagnostic.
        cmd = [QEMU, "-M", board, *COMMON, "-m", "64M", "-serial", "none",
               "-kernel", OUT / "ramcheck.elf",
               "-semihosting-config", "enable=on,target=native"]
        data = sp.run(cmd, stdout=sp.PIPE, stderr=sp.STDOUT,
                      text=True, timeout=5, check=True).stdout
        print(board, data, sep="\n")
        require("CONTROLS=PASS" in data and f"RESULT={expected} MiB" in data,
                "Unexpected RAM detection result")


class QMP:
    def __init__(self, path, proc):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(5)
        for _ in range(500):
            try:
                self.sock.connect(str(path))
                break
            except (FileNotFoundError, ConnectionRefusedError):
                if proc.poll() is not None:
                    raise RuntimeError(proc.stdout.read().decode(errors="replace"))
                time.sleep(.01)
        else:
            raise TimeoutError("QMP socket")
        self.stream = self.sock.makefile("rb")
        require("QMP" in json.loads(self.stream.readline()), "No QMP greeting")
        self.send("qmp_capabilities")

    def send(self, command, **args):
        req = {"execute": command, "arguments": args}
        self.sock.sendall(json.dumps(req).encode() + b"\n")
        while True:
            item = json.loads(self.stream.readline())
            if "event" not in item:
                require("return" in item, item)
                return item["return"]

    def close(self):
        self.stream.close()
        self.sock.close()


@contextlib.contextmanager
def machine(args):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "qmp"
        cmd = [QEMU, "-M", BOARD, *COMMON, "-qmp", f"unix:{path},server=on,wait=off", *args]
        p = sp.Popen(cmd, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.STDOUT, bufsize=0)
        try:
            with contextlib.closing(QMP(path, p)) as q:
                yield p, q
        finally:
            p.terminate()
            try:
                p.wait(timeout=3)
            except sp.TimeoutExpired:
                p.kill()
                p.wait()
            p.stdin.close()
            p.stdout.close()


def receive(p, marker, wait=10):
    end = time.monotonic() + wait
    data = b""
    while time.monotonic() < end:
        if not select.select([p.stdout], [], [], .1)[0]:
            continue
        chunk = os.read(p.stdout.fileno(), 8192)
        if not chunk:
            break
        data += chunk
        cleaned = ANSI.sub(b"", data).replace(b"\r", b"")
        if marker in cleaned and (marker != b"OK" or cleaned.endswith(b"\n")):
            return cleaned.decode(errors="replace")
    raise TimeoutError(f"No {marker!r} from guest. Last output {data[-450:]!r}")


def register_test():
    with machine(["-S", "-qtest", "stdio", "-qtest-log", "/dev/null"]) as (p, q):
        def request(s):
            p.stdin.write(s.encode() + b"\n")
            return receive(p, b"OK", wait=3).split("OK")[-1].strip()

        def words():
            return [int(request(f"readl {addr:#x}"), 16)
                    for addr in range(0xb8001000, 0xb8001014, 4)]

        defaults = [0x82216080, 0xad72d, 0, 0, 4]
        require(words() == defaults, "Bad initial ESDCTL registers")
        for i in range(5):
            request(f"writel {0xb8001000 + i * 4:#x} {10 + i:#x}")
        require(words() == list(range(10, 15)), "Register write failed")
        q.send("system_reset")
        for _ in range(50):
            if words() == defaults:
                break
            time.sleep(.01)
        else:
            raise RuntimeError("Reset did not restore ESDCTL")
    print("PASS five register writes, reset, default RAM and wrong-size rejection")


def fixture(path):
    """A 32 MiB FAT16 superfloppy with one harmless text file in eight clusters."""
    data = b"OpenX32\n" * 1024
    image = bytearray(32 * 1024 * 1024)
    struct.pack_into("<3s8sHBHBHHBHHHII", image, 0, b"\xeb\x3c\x90", b"MSDOS5.0",
                     512, 2, 1, 2, 512, 0, 0xf8, 128, 32, 64, 0, 65536)
    struct.pack_into("<BBBI11s8s", image, 36, 0x80, 0, 0x29, 42,
                     b"QEMU LAB   ", b"FAT16   ")
    image[510:512] = b"\x55\xaa"
    for sector in (1, 129):
        struct.pack_into("<10H", image, sector * 512, 0xfff8, 0xffff, *range(3, 10), 0xffff)
    struct.pack_into("<11sB14xHI", image, 257 * 512, b"PROBE   TXT", 0x20, 2, len(data))
    image[289 * 512:289 * 512 + len(data)] = data
    path.write_bytes(image)
    return hashlib.md5(data, usedforsecurity=False).hexdigest()


def command(p, text, wait=10):
    for char in (text + "\r").encode():
        p.stdin.write(bytes([char]))
        time.sleep(.005)  # Avoid overrunning the UART FIFO.
    response = receive(p, PROMPT, wait)
    print(response, end="", flush=True)
    return response


@contextlib.contextmanager
def usb_session(disk):
    before = hashlib.sha256(disk.read_bytes()).digest()
    args = ["-serial", "stdio", "-kernel", OUT / "start.elf",
            "-drive", f"if=none,id=media,format=raw,readonly=on,file={disk}"]
    with machine(args) as (p, q):
        banner = receive(p, b"stop autoboot")
        print(banner, end="", flush=True)
        require("Board: Behringer X32 - OpenX32" in banner, "Missing Barebox banner")
        command(p, "")
        require("20034000" in command(p, "md -l 0x53f80008+4"), "CCM mismatch")
        regs = command(p, "md -l 0xb8001000+0x14")
        require("82216080 000ad72d 00000000 00000000" in regs and
                "b8001010: 00000004" in regs, "ESDCTL mismatch")
        require("64 MiB) ram0" in command(p, "iomem"), "Missing ram0")
        command(p, "usb -s")
        q.send("device_add", driver="usb-storage", drive="media", bus="usb-bus.1", id="stick")
        media = [d["inserted"] for d in q.send("query-block") if d["device"] == "media"]
        require(len(media) == 1 and media[0]["ro"], "USB backing must be read-only")
        require("registering as disk0" in command(p, "usb -s"), "USB enumeration failed")
        command(p, "mount /dev/disk0 /mnt")
        require("/dev/disk0 on /mnt type fat" in command(p, "mount"), "Missing FAT mount")
        command(p, "ls -l /mnt")
        yield p
    require(hashlib.sha256(disk.read_bytes()).digest() == before, "USB image changed")
    print("\nPASS read-only USB backing unchanged")


def main():
    guest.build()
    control_tests()
    register_test()
    with tempfile.TemporaryDirectory() as tmp:
        disk = Path(tmp) / "probe.img"
        expected = fixture(disk)
        with usb_session(disk) as p:
            require(expected in command(p, "md5sum /mnt/PROBE.TXT"), "Readback mismatch")
    print("PASS OpenX32 Barebox and 8192-byte USB read")


if __name__ == "__main__":
    main()
