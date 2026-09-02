#!/usr/bin/env python3
import sys
import os
import argparse
import subprocess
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


def write_key_partition(port, keys_file, deployed_dir):
    try:
        image = load_image(Path(keys_file))
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
    print(f"Validated {image[0]} key(s)")
    with open("keys.bin", "wb") as f:
        f.write(image)

    # Use esptool to write the keys to the key partition
    cmd = [
        "python3", "-m", "esptool",
        "--chip", "esp32c3",
        "--port", port,
        "--baud", "921600",
        "write_flash",
        "0x310000",  # Address of the key partition
        "keys.bin"
    ]
    
    print("Running command:", " ".join(cmd))
    try:
        subprocess.run(cmd, check=True)
        print("Keys have been written to the device")
        
        # Move the keyfile to deployed directory after successful deployment
        keyfile_name = os.path.basename(keys_file)
        new_keyfile_path = os.path.join(deployed_dir, keyfile_name)
        
        os.rename(keys_file, new_keyfile_path)
        print(f"Keyfile has been moved to: {new_keyfile_path}")
        
    except subprocess.CalledProcessError as e:
        print(f"Error: Failed to write keys to the device: {e}")
    except FileNotFoundError:
        print("Error: esptool module not found. Please install it with 'pip install esptool'")
    except Exception as e:
        print(f"Error moving keyfile: {e}")
    
    # Clean up
    if os.path.exists('keys.bin'):
        os.remove('keys.bin')

if __name__ == '__main__':
    args = parse_args()
    
    # Setup directories and find the keyfile
    input_dir, deployed_dir = setup_directories()
    keys_file = find_keyfile(input_dir)
    print(f"Found keyfile: {os.path.basename(keys_file)}")
    
    # If port is not specified, auto-detect
    if not args.port:
        ports = list_available_ports()
        selected_port = select_port(ports)
    else:
        selected_port = args.port
    
    write_key_partition(selected_port, keys_file, deployed_dir) 