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

    // This must be set to use a custom random address
    NimBLEDevice::setOwnAddrType(BLE_ADDR_RANDOM);

    // Get key count and start with random index
    key_count = get_key_count();
    if (key_count > 0) {
        key_index = esp_random() % key_count;
        cycle = 0;
    } else {
        Serial.println("ERROR: No keys found in partition!");
    }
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

    const auto packet = beacon::encode(public_key);
    if (ble_hs_id_set_rnd(packet.address) != 0) {
        Serial.println("Could not configure beacon");
        delay(1000);
        return;
    }
    NimBLEAdvertising *pAdvertising = NimBLEDevice::getAdvertising();
    NimBLEAdvertisementData advData;
    advData.addData(std::string(reinterpret_cast<const char *>(packet.payload), sizeof(packet.payload)));
    pAdvertising->setAdvertisementData(advData);

    // Configure advertisement parameters
    pAdvertising->setMinInterval(0x0800);  // 1.28s
    pAdvertising->setMaxInterval(0x0800);  // 1.28s

    // Configure as non-connectable
    pAdvertising->setAdvertisementType(BLE_GAP_CONN_MODE_NON);

    // Enable scan response
    pAdvertising->setScanResponse(true);

    // Start advertising
    pAdvertising->start();
    delay(1000);  // Advertise for 1 second
    pAdvertising->stop();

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
