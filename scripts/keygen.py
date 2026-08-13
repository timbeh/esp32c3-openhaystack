#!/usr/bin/env python3
"""Generate OpenHaystack files compatible with macless-haystack."""

import argparse
import base64
import hashlib
import json
import secrets
import os
import re
import string
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric import ec

OUTPUT_FOLDER = Path(__file__).resolve().parent / "output"


def encode(data):
    return base64.b64encode(data).decode("ascii")


def generate_key():
    while True:
        pair = ec.generate_private_key(ec.SECP224R1()).private_numbers()
        public = pair.public_numbers.x.to_bytes(28, "big")
        digest = encode(hashlib.sha256(public).digest())
        # Some clients use the start of the hash as a filename.
        if "/" not in digest[:7]:
            return encode(pair.private_value.to_bytes(28, "big")), public, digest


def generate_files(prefix, count, yaml_name, verbose):
    private_keys = []
    keyfile = bytearray([count])
    records = []
    yaml = ["  keys:"]
    for i in range(count):
        private, public, digest = generate_key()
        private_keys.append(private)
        keyfile.extend(public)
        advertisement = encode(public)
        records.extend([
            f"Private key: {private}",
            f"Advertisement key: {advertisement}",
            f"Hashed adv key: {digest}",
        ])
        yaml.append(f'    - "{advertisement}"')
        if verbose:
            print(f"Generated key {i + 1} of {count}")

    # Keep the last key as the primary key for existing importers.
    device = {
        "id": secrets.randbelow(10_000_000),
        "colorComponents": [0, 1, 0, 1],
        "name": prefix,
        "privateKey": private_keys[-1],
        "icon": "",
        "isActive": True,
        "additionalKeys": private_keys[:-1],
    }
    files = {
        f"{prefix}.keys": ("\n".join(records) + "\n").encode(),
        f"{prefix}_devices.json": json.dumps([device], indent=2).encode(),
    }
    if yaml_name:
        files[f"{prefix}_{yaml_name}.yaml"] = ("\n".join(yaml) + "\n").encode()
    files[f"{prefix}_keyfile"] = bytes(keyfile)
    return files


parser = argparse.ArgumentParser()
parser.add_argument(
    '-n', '--nkeys', help='number of keys to generate', type=int, default=1)
parser.add_argument('-p', '--prefix', help='prefix of the keyfiles')
parser.add_argument(
    '-y', '--yaml', help='yaml file where to write the list of generated keys')
parser.add_argument(
    '-v', '--verbose', help='show progress without printing key material', action="store_true")
parser.add_argument(

    '-tinfs', '--thisisnotforstalking', help=argparse.SUPPRESS)

args = parser.parse_args()

MAX_KEYS = 1

if (args.thisisnotforstalking == 'i_agree'):
    MAX_KEYS = 50


if args.nkeys < 1 or args.nkeys > MAX_KEYS:
    raise argparse.ArgumentTypeError(
        "Number of keys out of range (between 1 and " + str(MAX_KEYS) + ")")


for name in (args.prefix, args.yaml):
    if name is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name):
        parser.error("Use a filename starting with a letter or digit and only letters, digits, _, . or -")

os.makedirs(OUTPUT_FOLDER, mode=0o700, exist_ok=True)


def create_file(name, mode='x'):
    def private_file(path, flags):
        return os.open(path, flags, 0o600)

    try:
        return open(os.path.join(OUTPUT_FOLDER, name), mode, opener=private_file)
    except FileExistsError:
        parser.error(f"{name} already exists. Choose a different prefix.")


prefix = ''

if args.prefix is None:
    prefix = ''.join(secrets.choice(string.ascii_uppercase +
                     string.digits) for _ in range(6))
else:
    prefix = args.prefix

files = generate_files(prefix, args.nkeys, args.yaml, args.verbose)
for name, data in files.items():
    with create_file(name, 'xb') as output:
        output.write(data)
print(f"Generated {prefix} in {OUTPUT_FOLDER}")
