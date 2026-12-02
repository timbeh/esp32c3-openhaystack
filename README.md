# ESP32-C3 OpenHaystack

Broadcast an [OpenHaystack](https://github.com/seemoo-lab/openhaystack) Bluetooth LE
advertisement from an ESP32-C3. This repository contains the firmware and the
tools for generating and flashing keys. You need a separate compatible client
to retrieve location reports. Broadcasting alone does not enroll a device in
Apple's Find My app or guarantee reports.

Use this only on property you own and with the consent of anyone carrying it.
A repeated Bluetooth advertisement can let nearby observers recognize the
device. This firmware has no built-in unwanted-tracking alert or speaker.

## Set up

Use an ESP32-C3 with 4 MB flash, a USB data cable and Python 3.11 or 3.13.
The PlatformIO target is ESP32-C3-DevKitM-1, using Arduino and NimBLE.
Check the board and back up any data you need before flashing. The firmware
upload replaces the existing application and partition table.

Run these commands from the repository root in a checkout containing this guide.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install platformio==6.1.18 -r scripts/requirements.txt
pio run
pio device list
```

In Windows PowerShell, use `py -3.11 -m venv .venv` and
`.\.venv\Scripts\Activate.ps1` for the first two steps.

## Upload the firmware

Replace `PORT` throughout with the board's serial port, such as
`/dev/cu.usbmodem1101`, `/dev/ttyACM0` or `COM4`. Close any serial monitor first.

```sh
pio run -t upload --upload-port PORT
```

A new board waits for a valid advertising key. An existing, compatible key
partition can be reused after a firmware update.

## Provision a key

Choose a unique prefix in place of `demo`. Generate once and back up the
private exports securely. Running the generator again with the same name
will stop to protect the existing files.

```sh
python scripts/keygen.py -p demo
python scripts/keywriter.py -k scripts/output/demo_keyfile --dry-run
python scripts/keywriter.py -k scripts/output/demo_keyfile -p PORT
```

The dry run only validates the file. The last command checks the chip and its
partition table, **replaces the key sector**, verifies the written bytes and
resets the board. With `-k` the original file stays in place.

| File in `scripts/output/` | Use |
| --- | --- |
| `demo_keyfile` | Public advertising key image. Flash this file only. |
| `demo_devices.json` | Private device export. Import it into a client that accepts this format. |
| `demo.keys` | Private key, advertising key and its hash. Keep this backup offline. |

Keep private exports out of source control, screenshots, logs and issue reports.
The files are unencrypted. If you used the previous generator, consider creating
a fresh key with a new prefix, importing the new device and reprovisioning the
board. Keep your old exports if you still need access to older reports.

### Existing files and the deployment queue

- The writer accepts a count byte followed by complete 28-byte advertising keys,
  or one standard Base64 advertising key per line. For a headerless binary file,
  specify `--format raw` explicitly. A raw file can otherwise look like a
  truncated count-prefixed file.
- Without `-k`, place a single `*_keyfile` in `scripts/input/`. The writer
  archives it in `scripts/deployed/` after verification. An existing archive
  with the same name blocks this operation.
- Without `-p`, the writer selects the only serial port or prompts you to choose.

The generator was adapted from [macless-haystack](https://github.com/dchristl/macless-haystack/blob/main/generate_keys.py).

## Troubleshooting

### Common Issues

1. **No keys found in partition**
   - Verify key upload using the keywriter script
   - Check the serial monitor for error messages

2. **Device not visible in Find My**
   - Ensure correct public keys are uploaded
   - Verify keys are registered in the OpenHaystack or equivalent app
   - Try the [`fix-hint-byte`](https://github.com/timbeh/esp32c3-openhaystack/tree/fix-hint-byte) branch which adds a missing hint byte (see below)

### Testing Branch: Hint Byte Fix

There is a testing branch [`fix-hint-byte`](https://github.com/timbeh/esp32c3-openhaystack/tree/fix-hint-byte) that adds a missing hint byte to the advertisement data. The current main branch advertises 29 bytes, but some Find My collecting devices may expect 30 bytes per the official OpenHaystack format. This fix adds the hint byte (`0x00`) to match Apple's Find My network advertisement specification.

If your beacon is not being detected by the Find My network, try the `fix-hint-byte` branch:

```bash
git checkout fix-hint-byte
pio run -t upload
```

**Please report back** if this improves detection by opening an issue or commenting on the relevant GitHub issue.

### Common Issues (continued)

3. **Port not detected**
   - Install correct USB drivers for your ESP32C3 board
   - Check device manager for COM port assignment


## Technical Details

### Architecture

- Built on NimBLE for Bluetooth LE functionality
- Uses ESP32C3's low-power capabilities
- Stores keys in dedicated flash partition

### Power Management Settings

The firmware is optimized for low power operation:
- Advertises for only 20ms
- Uses light sleep between advertisements

### Power Consumption

- Average current: ~20μA in sleep mode
- Peak current during advertisement: ~10mA
- Battery life depends on advertisement interval and sleep duration
