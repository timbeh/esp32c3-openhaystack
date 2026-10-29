#include <Arduino.h>
#include <NimBLEDevice.h>
#include <esp_partition.h>
#include <esp_random.h>

#include "beacon.h"

#define DELAY_IN_S 10
#define REUSE_CYCLES 30

static beacon::Key public_key;
static uint8_t key_index = 0;
static uint8_t cycle = 0;
static uint8_t key_count = 0;

int load_bytes_from_partition(uint8_t *dst, size_t size, int offset) {
    const esp_partition_t *keypart = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_DATA_NVS_KEYS, "key");
    if (keypart == NULL) {
        Serial.println("ERROR: Could not find key partition");
        return ESP_FAIL;
    }
    esp_err_t status = esp_partition_read(keypart, offset, dst, size);
    if (status != ESP_OK) {
        Serial.printf("ERROR: Could not read key from partition: %s\n", esp_err_to_name(status));
    }
    return status;
}

uint8_t get_key_count() {
    uint8_t keyCount[1];
    if (load_bytes_from_partition(keyCount, sizeof(keyCount), 0) != ESP_OK) {
        Serial.println("ERROR: Could not read the key count, stopping.");
        return 0;
    }
    return keyCount[0];
}

void setup() {
    Serial.begin(115200);
    Serial.println("ESP32-C3 OpenHaystack starting");

    // NimBLE initializes NVS. Standalone operation must not wait for USB.
    NimBLEDevice::init("ESP32C3");
    NimBLEDevice::setPower(ESP_PWR_LVL_P9);

    // Get key count and start with random index
    key_count = get_key_count();
    if (key_count > 0) {
        key_index = esp_random() % key_count;
        cycle = 0;
    } else {
        Serial.println("ERROR: No keys found in partition!");
    }
}

// Use NimBLE GAP directly so failures setting either half of the packet
// cannot be mistaken for a successful advertisement.
static int advertise(const beacon::Packet &packet) {
    if (ble_gap_adv_active()) {
        // Never change address or data while the previous window is still active.
        const int rc = ble_gap_adv_stop();
        return rc == 0 ? BLE_HS_EBUSY : rc;
    }
    int rc = ble_hs_id_set_rnd(packet.address);
    if (rc != 0) {
        return rc;
    }
    rc = ble_gap_adv_set_data(packet.payload, sizeof(packet.payload));
    if (rc != 0) {
        return rc;
    }

    ble_gap_adv_params params = {};
    params.conn_mode = BLE_GAP_CONN_MODE_NON;
    params.disc_mode = BLE_GAP_DISC_MODE_NON;  // No scan response
    params.itvl_min = params.itvl_max = 0x0500;  // 800 ms in 0.625 ms units
    constexpr int windowMs = 1000;
    // Bound the procedure even if the loop task is delayed or stop fails.
    rc = ble_gap_adv_start(BLE_OWN_ADDR_RANDOM, nullptr, windowMs + 100,
                           &params, nullptr, nullptr);
    if (rc != 0) {
        return rc;
    }
    delay(windowMs);
    return ble_gap_adv_stop();
}

void loop() {
    if (key_count == 0) {
        Serial.println("ERROR: No keys available, sleeping...");
        delay(5000);
        return;
    }

    // Load the key
    int address = 1 + (key_index * sizeof(public_key));
    if (load_bytes_from_partition(public_key, sizeof(public_key), address) != ESP_OK) {
        Serial.println("ERROR: Could not read the key, retrying...");
        delay(1000);
        return;
    }

    const int rc = advertise(beacon::encode(public_key));
    if (rc != 0) {
        Serial.printf("Advertising failed (NimBLE %d), retrying\n", rc);
        delay(1000);
        return;
    }

    // Update key cycling
    if (cycle >= REUSE_CYCLES) {
        key_index = (key_index + 1) % key_count;
        cycle = 0;
    } else {
        cycle++;
    }

    // Use delay instead of sleep
    delay(DELAY_IN_S * 1000);
}
