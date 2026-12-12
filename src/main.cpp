#include <Arduino.h>
#include <NimBLEDevice.h>
#include <esp_partition.h>
#include <esp_random.h>
#ifdef BEACON_DEEP_SLEEP
#include <esp_bt.h>
#include <esp_sleep.h>
#endif

#include "beacon.h"

constexpr uint32_t idleMs = 10000;

static const esp_partition_t *partition;
static uint8_t keyCount;
#ifdef BEACON_DEEP_SLEEP
// Retain only rotation progress. Reload the public key from flash after wake.
RTC_DATA_ATTR static beacon::Rotation rotation;
#else
static beacon::Rotation rotation;
#endif
static beacon::Packet cachedPacket;
static uint8_t loadedIndex = 0xff;

static bool loadPacket() {
    if (loadedIndex == rotation.index) {
        return true;
    }
    beacon::Key key;
    const size_t offset = 1 + rotation.index * sizeof(key);
    if (esp_partition_read(partition, offset, key, sizeof(key)) != ESP_OK ||
        !beacon::validAddress(key)) {
        return false;
    }
    cachedPacket = beacon::encode(key);
    loadedIndex = rotation.index;
    return true;
}

static void startBeacon() {
    partition = esp_partition_find_first(
        ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_DATA_NVS_KEYS, "key");
    uint8_t count;
    if (!partition || esp_partition_read(partition, 0, &count, 1) != ESP_OK ||
        !beacon::validCount(count, partition->size)) {
        return;
    }
#ifdef BEACON_DEEP_SLEEP
    const bool resume = esp_sleep_get_wakeup_cause() == ESP_SLEEP_WAKEUP_TIMER &&
                        rotation.index < count &&
                        rotation.completed < beacon::windowsPerKey;
#else
    constexpr bool resume = false;
#endif
    if (!resume) {
        rotation.index = esp_random() % count;
        rotation.completed = 0;
    }
    if (!loadPacket()) {
        return;
    }

    // NimBLE initializes NVS. Standalone operation must not wait for USB.
    NimBLEDevice::init("ESP32C3");
    NimBLEDevice::setPower(ESP_PWR_LVL_P9);
    keyCount = count;
    Serial.println("Beacon ready");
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

static void waitForNextWindow() {
#ifdef BEACON_DEEP_SLEEP
    if (esp_sleep_enable_timer_wakeup(idleMs * 1000ULL) == ESP_OK) {
        NimBLEDevice::deinit();
        if (esp_bt_controller_get_status() == ESP_BT_CONTROLLER_STATUS_IDLE) {
            esp_deep_sleep_start();
        }
        // Never reuse a partially shut down stack.
        Serial.println("Bluetooth shutdown failed, restarting");
        delay(idleMs);
        ESP.restart();
        return;
    }
    Serial.println("Could not arm sleep timer, staying awake");
#endif
    delay(idleMs);
}

void setup() {
    Serial.begin(115200);
    startBeacon();
}

void loop() {
    if (keyCount == 0) {
        Serial.println("Cannot load keys. Check provisioning. Retrying in 5 seconds.");
        delay(5000);
        startBeacon();
        return;
    }
    if (!loadPacket()) {
        Serial.println("Missing or invalid key data. Run keywriter and reset.");
        delay(5000);
        return;
    }

    const int rc = advertise(cachedPacket);
    if (rc != 0) {
        Serial.printf("Advertising failed (NimBLE %d), retrying\n", rc);
        delay(1000);
        return;
    }

    rotation.advance(keyCount);
    waitForNextWindow();
}
