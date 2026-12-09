#!/usr/bin/env python3
import argparse
import base64
import binascii
import hashlib
import os
import struct
import sys
from pathlib import Path

import esptool
import serial.tools.list_ports

SCRIPT_DIR = Path(__file__).resolve().parent


def select_port():
    ports = sorted(serial.tools.list_ports.comports(), key=lambda p: p.device)
    if not ports:
        raise ValueError("No serial ports found. Connect the ESP32-C3 or use --port.")
    if len(ports) == 1:
        print(f"Selected {ports[0].device}")
        return ports[0].device

    for i, port in enumerate(ports):
        print(f"[{i}] {port.device} - {port.description}")
    while True:
        try:
            choice = int(input("Select port number: "))
            if 0 <= choice < len(ports):
                return ports[choice].device
        except ValueError:
            pass
        except EOFError:
            raise ValueError("Specify a serial port with --port") from None
        print("Invalid selection. Please try again.")


def find_keyfile():
    files = list((SCRIPT_DIR / "input").glob("*_keyfile"))
    if len(files) != 1 or not files[0].is_file() or files[0].is_symlink():
        raise ValueError("Provide --keyfile or put one *_keyfile in scripts/input/")
    return files[0]


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Write public keys to an ESP32-C3")
    parser.add_argument(
        "-p", "--port", help="serial port (default: auto-select or prompt)"
    )
    parser.add_argument(
        "-k", "--keyfile", type=Path, help="input file to flash in place"
    )
    parser.add_argument(
        "--format",
        choices=("auto", "counted", "base64", "raw"),
        default="auto",
        help="auto detects counted binary and Base64. Request raw explicitly.",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="validate locally without serial access"
    )
    return parser.parse_args(argv)


KEY_SIZE = 28
PARTITION_SIZE = 0x1000
MAX_KEYS = (PARTITION_SIZE - 1) // KEY_SIZE


def parse_keyfile(data, fmt="auto"):
    """Return the exact count-prefixed flash image, or reject the entire input."""
    if fmt == "auto":
        # Raw binary cannot be distinguished from a truncated counted file.
        # A text file can coincidentally have the length implied by its first letter.
        text = all(32 <= b <= 126 or b in b"\r\n\t" for b in data)
        fmt = "base64" if text else "counted"

    if fmt == "counted":
        if not data or len(data) != 1 + data[0] * KEY_SIZE:
            raise ValueError("Binary key count does not match file length")
        raw = data[1:]
    elif fmt == "raw":
        raw = data
    elif fmt == "base64":
        keys = []
        for number, line in enumerate(data.splitlines(), 1):
            line = line.strip()
            if not line:
                continue
            try:
                key = base64.b64decode(line, validate=True)
            except binascii.Error:
                raise ValueError(f"Invalid Base64 on line {number}") from None
            if len(key) != KEY_SIZE or base64.b64encode(key) != line:
                raise ValueError(
                    f"Expected one Base64 advertising key on line {number}"
                )
            keys.append(key)
        raw = b"".join(keys)
    else:
        raise ValueError("Unknown key format")

    count, remainder = divmod(len(raw), KEY_SIZE)
    if remainder or not 1 <= count <= MAX_KEYS:
        raise ValueError(f"Expected 1 to {MAX_KEYS} complete 28-byte advertising keys")
    for offset in range(0, len(raw), KEY_SIZE):
        # NimBLE rejects static addresses whose 46 variable bits are all equal.
        address = int.from_bytes(raw[offset : offset + 6], "big") & ((1 << 46) - 1)
        if address in (0, (1 << 46) - 1):
            raise ValueError(f"Invalid BLE address at key {offset // KEY_SIZE + 1}")
    return bytes([count]) + raw


def load_image(path, fmt="auto"):
    if path.resolve().name.lower().endswith((".keys", "_devices.json")):
        raise ValueError("Private exports cannot be flashed. Use the public _keyfile.")
    with path.open("rb") as source:
        data = source.read(16385)
    if len(data) > 16384:
        raise ValueError("Key file too large")
    return parse_keyfile(data, fmt)


KEY_OFFSET = 0x310000
TABLE_OFFSET = 0x8000
TABLE_SIZE = 0xC00
ENTRY = struct.Struct("<2sBBII16sI")


def check_partition_table(table):
    """Require a checksummed ESP-IDF table with one matching, unshared key sector."""
    found = False
    for pos in range(0, TABLE_SIZE, ENTRY.size):
        record = table[pos : pos + ENTRY.size]
        if len(record) != ENTRY.size:
            break
        if record[:16] == b"\xeb\xeb" + b"\xff" * 14:
            # ESP-IDF uses MD5 here as a format checksum.
            digest = hashlib.md5(table[:pos], usedforsecurity=False).digest()
            if found and digest == record[16:]:
                return
            break
        magic, kind, subtype, offset, size, label, flags = ENTRY.unpack(record)
        if magic != b"\xaa\x50":
            break
        if label.rstrip(b"\0") == b"key":
            # data / nvs_keys, with the original label, offset, size and no flags.
            if found or (kind, subtype, offset, size, flags) != (
                1,
                4,
                KEY_OFFSET,
                PARTITION_SIZE,
                0,
            ):
                break
            found = True
        elif offset < KEY_OFFSET + PARTITION_SIZE and offset + size > KEY_OFFSET:
            break
    raise ValueError(
        "Unexpected partition table. Upload this project's firmware first."
    )


def write_key_partition(port, image):
    with esptool.detect_chip(port=port) as chip:
        if chip.CHIP_NAME != "ESP32-C3":
            raise ValueError("Expected an ESP32-C3")
        esp = esptool.run_stub(chip)
        esptool.attach_flash(esp)
        table = esptool.read_flash(esp, TABLE_OFFSET, TABLE_SIZE)
        check_partition_table(table)
        esptool.write_flash(esp, [(KEY_OFFSET, image)])
        if esptool.read_flash(esp, KEY_OFFSET, len(image)) != image:
            raise ValueError("Key partition readback failed")
        esptool.reset_chip(esp)


def main(argv=None):
    args = parse_args(argv)
    try:
        path = args.keyfile or find_keyfile()
        image = load_image(path, args.format)
        print(f"Validated {image[0]} key(s), {len(image)} bytes at {KEY_OFFSET:#x}")
        if args.dry_run:
            return

        # Only the original scripts/input queue moves files after a verified write.
        target = SCRIPT_DIR / "deployed" / path.name
        if not args.keyfile:
            target.parent.mkdir(mode=0o700, exist_ok=True)
            if target.exists() or target.is_symlink():
                raise FileExistsError(
                    f"{target} already exists. Use -k to keep the input."
                )

        write_key_partition(args.port or select_port(), image)
        print("Key partition verified")
        if not args.keyfile:
            # A queued file can be replaced while the board is connected.
            if path.is_symlink() or load_image(path, args.format) != image:
                raise ValueError(
                    "Queued input changed during flashing. Skipped archive."
                )
            os.link(path, target)  # Atomic, never overwrites an existing deployment.
            path.unlink()
            print(f"Archived input in {target}")
    except (OSError, ValueError, esptool.FatalError) as exc:
        sys.exit(f"Error: {exc}")


if __name__ == "__main__":
    main()
