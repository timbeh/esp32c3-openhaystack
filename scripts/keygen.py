#!/usr/bin/env python3
"""Generate OpenHaystack files compatible with macless-haystack."""

import argparse
import base64
import hashlib
import json
import os
import re
import secrets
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
        records.extend(
            [
                f"Private key: {private}",
                f"Advertisement key: {advertisement}",
                f"Hashed adv key: {digest}",
            ]
        )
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


def save_files(folder, files):
    """Create one export set exclusively, rolling back only files we created."""
    if folder.is_symlink():
        raise ValueError("Refusing to write keys through an output directory symlink")
    folder.mkdir(mode=0o700, exist_ok=True)
    created = []
    try:
        for name, data in files.items():
            path = folder / name
            with open(
                path, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)
            ) as out:
                created.append(path)
                out.write(data)
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        raise


def filename(value):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", value):
        raise argparse.ArgumentTypeError(
            "Use a letter or digit first, then letters, digits, underscores, dots or hyphens"
        )
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-n", "--nkeys", type=int, default=1)
    parser.add_argument("-p", "--prefix", type=filename, help="prefix of the keyfiles")
    parser.add_argument(
        "-y",
        "--yaml",
        type=filename,
        help="also write PREFIX_NAME.yaml",
        metavar="NAME",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="show progress")
    parser.add_argument("-tinfs", "--thisisnotforstalking", help=argparse.SUPPRESS)
    args = parser.parse_args()
    limit = 50 if args.thisisnotforstalking == "i_agree" else 1
    if not 1 <= args.nkeys <= limit:
        parser.error(f"Number of keys must be between 1 and {limit}")

    prefix = args.prefix or "".join(
        secrets.choice(string.ascii_uppercase + string.digits) for _ in range(6)
    )
    files = generate_files(prefix, args.nkeys, args.yaml, args.verbose)
    try:
        save_files(OUTPUT_FOLDER, files)
    except FileExistsError:
        parser.error("Output already exists. Choose a different prefix.")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Generated {prefix} in {OUTPUT_FOLDER}")
    print(f"Flash only {prefix}_keyfile. Keep .keys and _devices.json private.")


if __name__ == "__main__":
    main()
