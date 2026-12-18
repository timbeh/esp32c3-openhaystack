# Verification

## Local tests

From the repository root, activate the environment from the [installation guide](../README.md#installation).
Use a C++11 compiler for the packet tests. These commands work on macOS and Linux.

```sh
python -m unittest discover -s test -v
mkdir -p build
c++ -std=c++11 -Wall -Wextra -Werror -pedantic -Iinclude test/beacon.cpp -o build/beacon
./build/beacon
pio run -e esp32-c3-devkitm-1
pio run -e battery
```

The Python tests generate disposable keys in temporary directories. Serial
access is mocked. The C++ test checks lengths, byte order, the hint, address
validity, bounds and rotation. A successful C++ run exits silently.
[CI](../.github/workflows/checks.yml) also checks the compiled partition
tables against the writer and runs the C++ checks with undefined behavior
sanitization.

## Board checks before a release

Use a spare ESP32-C3 with 4 MB of flash and a disposable test key. These steps
replace the application, partition table and advertising keys. Record the
board revision, connection type, commit and profile with each result.

1. **Provisioning.** Start with an unprovisioned test board. Upload the default
   firmware. Check that it waits for a key and that it emits no OpenHaystack
   advertisements. Run the dry run, then flash the public key. Expect a
   successful readback and reset. Confirm the original file remains with `-k`.
2. **Standalone boot.** Power cycle without a serial monitor or data connection.
   Check with a BLE scanner over several windows. Confirm a non-connectable,
   non-scannable advertisement. A matching local packet establishes radio
   operation only.
3. **Packet.** Check a raw capture against the public file locally. Expect
   `1e ff 4c 00 12 19 00`, the last 22 public bytes, the top two bits of the
   first public byte in a separate byte, and a zero hint. Some scanners hide the
   length, type or company identifier. Confirm the displayed address has its
   two high bits set and matches the first six public bytes otherwise.
4. **Persistence.** Upload the firmware again without erasing flash. Verify
   that the same advertising key is used after a cold boot.
5. **Battery profile.** Check multiple wake cycles, including at least 31
   windows for a provisioned multi-key test fixture. Verify the index advances
   after 30 successful windows and USB recovers in bootloader mode. Compare
   current over complete cycles at the same supply voltage. Include boot and
   radio peaks and record whether LEDs, a regulator or a USB bridge were powered.
6. **Client.** If testing a compatible client, import only the disposable
   private export and verify retrieval separately. Record the client version
   and whether a fresh report arrived.

For a public issue, include the step that failed, profile, tool versions and
redacted error text. Keep private exports, packet captures, device addresses,
serial numbers and location history out of the report.
