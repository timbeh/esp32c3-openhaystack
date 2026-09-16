#!/usr/bin/env python3
import sys
import hashlib
import struct
import os
import argparse
import esptool
import base64
import binascii
from pathlib import Path
import serial.tools.list_ports
import glob

def list_available_ports():
    """Return a list of available serial ports"""
    ports = list(serial.tools.list_ports.comports())
    return ports

def select_port(ports):
    """Let the user select a port from a list"""
    if not ports:
        print("No serial ports found. Please connect your ESP32C3 device.")
        sys.exit(1)
    
    if len(ports) == 1:
        selected_port = ports[0].device
        print(f"Automatically selected the only available port: {selected_port}")
        return selected_port
    
    print("Available serial ports:")
    for i, port in enumerate(ports):
        print(f"[{i}] {port.device} - {port.description}")
    
    try:
        choice = int(input("Select port number: "))
        if 0 <= choice < len(ports):
            return ports[choice].device
        else:
            print("Invalid selection. Please try again.")
            return select_port(ports)
    except ValueError:
        print("Please enter a number.")
        return select_port(ports)

def setup_directories():
    """Create input and deployed directories if they don't exist"""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    input_dir = os.path.join(script_dir, 'input')
    deployed_dir = os.path.join(script_dir, 'deployed')
    
    # Create directories if they don't exist
    os.makedirs(input_dir, exist_ok=True)
    os.makedirs(deployed_dir, exist_ok=True)
    
    return input_dir, deployed_dir

def find_keyfile(input_dir):
    """Find the keyfile in the input directory"""
    keyfiles = glob.glob(os.path.join(input_dir, '*_keyfile'))
    
    if not keyfiles:
        print(f"Error: No keyfile found in the {input_dir} directory. Please place a file ending with '_keyfile' in the input directory.")
        sys.exit(1)
    
    if len(keyfiles) > 1:
        print("Multiple keyfiles found. Please ensure only one keyfile exists in the input directory.")
        for kf in keyfiles:
            print(f"- {os.path.basename(kf)}")
        sys.exit(1)
    
    return keyfiles[0]

def parse_args():
    parser = argparse.ArgumentParser(description='Write keys to ESP32C3 key partition')
    parser.add_argument('--port', '-p', help='Serial port of ESP32C3 (if not provided, will auto-detect)')
    return parser.parse_args()

KEY_SIZE = 28
PARTITION_SIZE = 0x1000
MAX_KEYS = (PARTITION_SIZE - 1) // KEY_SIZE


def parse_keyfile(data, fmt="auto"):
    """Return the exact count-prefixed flash image, or reject the entire input."""
    if fmt == "auto":
        # Raw binary cannot be distinguished from a truncated counted file.
        fmt = "counted" if data and len(data) == 1 + data[0] * KEY_SIZE else "base64"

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
                raise ValueError(f"Expected one Base64 advertising key on line {number}")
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
    if path.name.endswith((".keys", "_devices.json")):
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
            if found or (kind, subtype, offset, size, flags) != (1, 4, KEY_OFFSET, PARTITION_SIZE, 0):
                break
            found = True
        elif offset < KEY_OFFSET + PARTITION_SIZE and offset + size > KEY_OFFSET:
            break
    raise ValueError("Unexpected partition table. Upload this project's firmware first.")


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


def main():
    args = parse_args()
    input_dir, deployed_dir = setup_directories()
    path = Path(find_keyfile(input_dir))
    target = Path(deployed_dir) / path.name
    try:
        image = load_image(path)
        print(f"Validated {image[0]} key(s)")
        if target.exists():
            raise FileExistsError(f"{target} already exists")
        port = args.port or select_port(list_available_ports())
        write_key_partition(port, image)
        print("Key partition verified")
        os.link(path, target)
        path.unlink()
    except (OSError, ValueError, esptool.FatalError) as exc:
        sys.exit(f"Error: {exc}")


if __name__ == "__main__":
    main()
