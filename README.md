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

## Firmware profiles

| Profile | Radio schedule | Between windows |
| --- | --- | --- |
| `esp32-c3-devkitm-1` (default) | 1 second of advertising at an 800 ms interval | 10 second delay, USB stays available |
| `battery` (experimental) | Same advertising window | Bluetooth shutdown, 10 second deep sleep, then reboot |

Both profiles use non-connectable, non-scannable advertising. A window counts
toward rotation only when the Bluetooth calls succeed. With multiple keys,
the firmware advances after 30 successful windows. A single key stays in use.

To try deep sleep, first provision and check the default profile. Then run
`pio run -e battery -t upload --upload-port PORT`. Expect native USB to disappear
during sleep. Wake and initialization add time to the cycle. A board without
a usable key stays awake for provisioning. Current draw and battery life need
measurement on your board.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| No serial port | Use a data cable and run `pio device list`. If the board is sleeping, enter its bootloader using the board's BOOT and RESET buttons. |
| Missing or invalid key data | Check that you uploaded this firmware, validate the public file with `--dry-run`, then write it and reset. |
| Unexpected partition table | Confirm the board and upload the firmware with its [partition table](partitions.csv). The writer refuses mismatched layouts. |
| No location reports | Check the BLE packet first, then confirm the client imported the matching private export. Report availability depends on the client and network. |

The native USB serial monitor runs at 115200 baud. Close it before flashing.

```sh
pio device monitor --port PORT --baud 115200
```

## Packet and storage

The firmware includes the hint byte discussed in [issue #1](https://github.com/timbeh/esp32c3-openhaystack/issues/1).
The complete data structure is **31 bytes**. The leading `0x1e` counts the
following 30 bytes, including the `0xff` type. The manufacturer data occupies
29 bytes and ends with a zero hint. This follows the
[OpenHaystack ESP32 reference](https://github.com/seemoo-lab/openhaystack/blob/main/Firmware/ESP32/main/openhaystack_main.c).

The `key` partition at `0x310000` occupies a single 4096-byte sector. It holds
one count byte and up to 146 public advertising keys. The existing `nvs_keys`
subtype is retained for layout compatibility. The firmware reads raw bytes
and never needs your private key.

## Testing

The [verification guide](docs/verification.md) covers local tests, both builds,
board checks and what to include in a redacted bug report.
