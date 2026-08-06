#!/usr/bin/env python3
import base64
import hashlib
import secrets
from cryptography.hazmat.primitives.asymmetric import ec
import argparse
import re
import os
import string
from string import Template
import struct

# Get the directory where the script is located
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_FOLDER = os.path.join(SCRIPT_DIR, 'output/')
TEMPLATE = Template('{'
                    '\"id\": $id,'
                    '\"colorComponents\": ['
                    '    0,'
                    '    1,'
                    '    0,'
                    '    1'
                    '],'
                    '\"name\": \"$name\",'
                    '\"privateKey\": \"$privateKey\",'
                    '\"icon\": \"\",'
                    '\"isActive\": true,'
                    '\"additionalKeys\": [$additionalKeys]'
                    '}')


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

if args.yaml:
    yaml = create_file(prefix + '_' + args.yaml + '.yaml')
    yaml.write('  keys:\n')


keyfile = create_file(prefix + '_keyfile', 'xb')

keyfile.write(struct.pack("B", args.nkeys))

devices = create_file(prefix + '_devices.json')
devices.write('[\n')

fname = '%s.keys' % (prefix)
keys = create_file(fname)


print(f'Output will be written to {OUTPUT_FOLDER}')
additionalKeys = []
i = 0
while i < args.nkeys:
    pair = ec.generate_private_key(ec.SECP224R1()).private_numbers()
    priv_bytes = pair.private_value.to_bytes(28, 'big')
    adv_bytes = pair.public_numbers.x.to_bytes(28, 'big')

    priv_b64 = base64.b64encode(priv_bytes).decode("ascii")
    adv_b64 = base64.b64encode(adv_bytes).decode("ascii")
    s256_b64 = base64.b64encode(hashlib.sha256(adv_bytes).digest()).decode("ascii")

    if '/' in s256_b64[:7]:
        print(
            'Key skipped and regenerated, because there was a / in the b64 of the hashed pubkey :(')
        continue
    else:
        i += 1

    keyfile.write(adv_bytes)

    if i < args.nkeys:
        additionalKeys.append(priv_b64)  # The last one is the leading one

    if args.verbose:
        print(f'Generated key {i} of {args.nkeys}')

    keys.write('Private key: %s\n' % priv_b64)
    keys.write('Advertisement key: %s\n' % adv_b64)
    keys.write('Hashed adv key: %s\n' % s256_b64)
    if args.yaml:
        yaml.write('    - "%s"\n' % adv_b64)

addKeysS = ''
if (len(additionalKeys) > 0):
    addKeysS = "\"" + "\",\"".join(additionalKeys) + "\""


devices.write(TEMPLATE.substitute(name=prefix,
                                  id=str(secrets.choice(
                                      range(0, 10000000))),
                                  privateKey=priv_b64,
                                  additionalKeys=addKeysS
                                  ))

devices.write(']')
