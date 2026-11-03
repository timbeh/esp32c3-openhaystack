#include <assert.h>

#include "beacon.h"

int main() {
    assert(!beacon::validCount(0, 4096));
    assert(!beacon::validCount(255, 4096));
    assert(!beacon::validCount(1, 28));
    assert(beacon::validCount(1, 29));
    assert(beacon::validCount(146, 4096));
    assert(!beacon::validCount(147, 4096));

    beacon::Key invalid = {};
    invalid[0] = 0xc0;
    assert(!beacon::validAddress(invalid));
    memset(invalid, 0xff, sizeof(invalid));
    invalid[0] = 0x3f;
    assert(!beacon::validAddress(invalid));
    invalid[5] = 0xfe;
    assert(beacon::validAddress(invalid));

    // A non-palindromic vector with embedded zeros catches byte order and
    // accidental C-string truncation. Exercise every possible first byte.
    beacon::Key key = {};
    for (unsigned i = 1; i < sizeof(key); ++i) {
        key[i] = i;
    }
    key[10] = 0;

    const uint8_t header[] = {0x1e, 0xff, 0x4c, 0x00, 0x12, 0x19, 0x00};
    for (unsigned i = 0; i < 256; ++i) {
        key[0] = i;
        auto packet = beacon::encode(key);
        assert(sizeof(packet.payload) == 31);
        assert(packet.payload[0] + 1u == sizeof(packet.payload));
        assert(packet.payload[5] + 6u == sizeof(packet.payload));
        assert(memcmp(packet.payload, header, sizeof(header)) == 0);
        assert(memcmp(packet.payload + 7, key + 6, 22) == 0);
        assert(packet.payload[29] == (i >> 6));
        assert(packet.payload[30] == 0);

        const uint8_t expected[] = {5, 4, 3, 2, 1, static_cast<uint8_t>(i | 0xc0)};
        assert(memcmp(packet.address, expected, sizeof(expected)) == 0);
    }
}
