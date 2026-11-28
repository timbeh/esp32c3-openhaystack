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

### Adding Your Keys

1. Generate keys using the included keygen.py script (modified generate_keys.py from [macless-haystack](https://github.com/dchristl/macless-haystack))
   ```bash
   python3 scripts/keygen.py
   ```

2. It will generate your keys into the scripts/output folder. 
   - Copy the PREFIX_keyfile to the scripts/input folder
   - You can import the PREFIX_devices.json to the [OpenHaystack macOS App](https://github.com/seemoo-lab/openhaystack)

3. Upload the keys to your ESP32C3:
   ```bash
   python3 scripts/keywriter.py
   ```
   The script will:
   - Auto-detect your ESP32C3 device
   - Present a selection menu if multiple ports are found

   For manual port or keyfile specification:
   ```bash
   python3 scripts/keywriter.py -p /dev/tty.usbserial-XXXX -k your_keyfile
   ```

4. After uploading keys, reset the device. It will automatically start advertising.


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
