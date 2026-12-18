# ESP32-C3 code review

The baseline is [5dd2779](https://github.com/timbeh/esp32c3-openhaystack/tree/5dd2779).
The review covers the PlatformIO build, firmware, key tools, flash layout,
tests and installation guide. Measurements below use firmware revision
`5509a7a`.

## Findings and changes

| Priority | Baseline behavior | Change |
| --- | --- | --- |
| High | The generator recursively removed every previous export. A second run could destroy the only copy of a private key. | [Key generation](../scripts/keygen.py) creates files exclusively and cleans up partial sets on failure. |
| High | Private keys used [Python's general-purpose PRNG](https://docs.python.org/3/library/random.html). Verbose mode printed them. | Key generation now uses [cryptography](https://cryptography.io/en/latest/hazmat/primitives/asymmetric/ec/) and logs progress only. Existing keys remain unchanged. |
| High | The writer silently truncated malformed input, overwrote a local `keys.bin`, and could write a fixed address on a different flash layout. | [The writer](../scripts/keywriter.py) validates all records, checks the chip and partition table, writes from memory, then compares the flash readback. Failed operations return a nonzero exit code. |
| High | The USB serial wait could block boot indefinitely. Erased flash was interpreted as 255 keys. | [Startup](../src/main.cpp) requires no USB host and retries key reads before initializing BLE. It checks the count against partition capacity and validates each selected address. |
| High | The transmitted data omitted the zero hint even though a separate unused buffer included it. Setup and transmission errors went unchecked. | [One encoder](../include/beacon.h) supplies the complete 31 bytes. Failed GAP operations no longer advance the key counter. |
| Medium | The 1.28 second interval exceeded the 1 second active window. The counter reused a key 31 times. | The interval is 800 ms and the counter advances after 30 successful windows. This changes radio timing and needs a physical comparison. |
| Medium | Every window repeated flash lookup, key reads, payload construction and identifying serial dumps. | The default profile caches one encoded packet until the selected key changes. Unused Bluetooth roles and per-window dumps are gone. |
| Medium | The guide described light sleep and quoted current figures while the code used a delay. | The default retains the delay. The experimental battery build shuts down Bluetooth before [timer-based deep sleep](https://docs.espressif.com/projects/esp-idf/en/v4.4.8/esp32c3/api-reference/system/sleep_modes.html). |

## Local measurements

Both builds used PlatformIO Core 6.1.18, Espressif32 6.10.0, Arduino 2.0.17
and NimBLE-Arduino 1.4.3 on macOS. The same 1 MiB application slot and
4 KiB key sector were used throughout. The generated partition tables were
byte-identical.

| PlatformIO release build | Flash bytes | Static RAM bytes | Compiler warnings |
| --- | ---: | ---: | ---: |
| Baseline | 528,556 | 23,076 | 484 |
| Default | 408,274 | 21,252 | 0 |
| Battery | 415,206 | 21,388 | 0 |

The default saves 120,282 flash bytes (22.8%) and 1,824 static RAM bytes
(7.9%). The original warnings were repetitions of four NimBLE macro
redefinitions. PlatformIO's size report excludes runtime heap and stack peaks.

## Evidence and remaining checks

- All 19 Python tests passed with Python 3.11 and 3.13. Tests use disposable
  files and mock the serial connection. A clean installation, key generation
  and offline writer validation also passed.
- Native C++ tests covered all 256 first-byte values and key rotation.
  A separate temporary host simulation exercised 91 windows per profile,
  including injected flash and BLE failures. Simulated wakes do not test
  RTC retention on silicon.
- [Release checks](verification.md) still require an ESP32-C3, a BLE capture
  and a current measurement. No physical write, client import or live report
  retrieval was tested. The workflow was linted and its commands were run
  locally. Hosted CI remains to be observed.
- The raw key format has no per-record checksum. Readback verifies the write
  at provisioning time. Later corruption that leaves a plausible address
  can go undetected. Keep the original exports for recovery.
- The previous README linked an absent MIT license. Its credited
  [macless-haystack source](https://github.com/dchristl/macless-haystack)
  lists AGPL-3.0. The unsupported badge was removed. Confirm the provenance
  and license for this repository before advertising redistribution terms.
