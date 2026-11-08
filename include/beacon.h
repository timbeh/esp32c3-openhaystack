#pragma once

#include <stdint.h>
#include <string.h>

namespace beacon {

using Key = uint8_t[28];

inline bool validCount(uint8_t count, size_t partitionSize) {
    return count != 0 && count != 0xff && 1 + count * sizeof(Key) <= partitionSize;
}

inline bool validAddress(const Key &key) {
    // The 46 variable bits of a static random address cannot all match.
    uint8_t any = key[0] & 0x3f;
    uint8_t all = key[0] | 0xc0;
    for (unsigned i = 1; i < 6; ++i) {
        any |= key[i];
        all &= key[i];
    }
    return any != 0 && all != 0xff;
}

constexpr uint8_t windowsPerKey = 30;

struct Rotation {
    uint8_t index;
    uint8_t completed;

    void advance(uint8_t count) {
        if (++completed == windowsPerKey) {
            index = (index + 1) % count;
            completed = 0;
        }
    }
};

struct Packet {
    uint8_t address[6];  // NimBLE native order, least significant byte first
    uint8_t payload[31];
};

inline Packet encode(const Key &key) {
    Packet packet = {{}, {0x1e, 0xff, 0x4c, 0x00, 0x12, 0x19, 0x00}};
    for (unsigned i = 0; i < 6; ++i) {
        packet.address[5 - i] = key[i];
    }
    packet.address[5] |= 0xc0;  // Static random address
    memcpy(packet.payload + 7, key + 6, 22);
    packet.payload[29] = key[0] >> 6;  // Bits displaced by the address type
    packet.payload[30] = 0x00;         // Hint
    return packet;
}

}  // namespace beacon
