#pragma once

#include <stdint.h>
#include <string.h>

namespace beacon {

using Key = uint8_t[28];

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
