// Host-side framing and USB MIDI recovery tests. Compile with -Itests/native -Isrc.
#include "BridgeWire.h"

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <vector>

namespace {
using Bytes = std::vector<uint8_t>;
unsigned valid = 0, bad = 0, cuts = 0, events = 0, rejected = 0;
uint32_t state = 0x5eed1101;
uint8_t randomByte() {
    state = 1664525u * state + 1013904223u;
    return state >> 24;
}

Bytes frame(uint8_t type, uint8_t size, const Bytes &data, bool damaged = false) {
    Bytes raw{type}, output{BRIDGE_START};
    if (type == BRIDGE_DATA || type == BRIDGE_SYSEX) raw.push_back(size);
    raw.insert(raw.end(), data.begin(), data.end());
    uint8_t sum = 0;
    for (uint8_t byte : raw) {
        sum ^= byte;
        for (unsigned n = 0; n < 8; ++n) sum = (sum << 1) ^ ((sum & 128) ? 7 : 0);
    }
    raw.push_back(damaged ? sum ^ 1 : sum);
    for (uint8_t byte : raw) {
        if (byte >= 254) output.push_back(254);
        output.push_back(byte >= 254 ? byte - 254 : byte);
    }
    return output;
}

void accept(BridgeReceiver &rx, const Bytes &wire, uint8_t type, const Bytes &data) {
    for (size_t i = 0; i < wire.size(); ++i) {
        uint8_t result = bridgeReceive(&rx, wire[i]);
        if (!i && result == BRIDGE_BAD_FRAME) continue; // start after incomplete frame
        assert(result == (i + 1 == wire.size() ? type : 0));
    }
    assert(!rx.phase && !rx.escaped);
    if (type == BRIDGE_BAD_FRAME) {
        ++bad;
        return;
    }
    ++valid;
    assert(rx.length == data.size());
    assert(std::equal(data.begin(), data.end(), type == BRIDGE_CREDIT ? rx.control : rx.data));
}

void recovery() {
    BridgeReceiver rx{};
    for (unsigned i = 0; i < 65536; ++i) {
        const uint8_t types[] = {BRIDGE_DATA, BRIDGE_SYSEX, BRIDGE_CREDIT, BRIDGE_HEARTBEAT};
        uint8_t type = types[i % 4], size = 4 * (1 + ((i / 4) % 16));
        Bytes data(type == BRIDGE_DATA ? size : type == BRIDGE_SYSEX ? 3 * size / 4 :
                   type == BRIDGE_CREDIT ? 5 : 0);
        for (auto &b : data) b = i % 7 ? randomByte() : 254 + (randomByte() & 1);
        const Bytes good = frame(type, size, data);
        accept(rx, frame(type, size, data, true), BRIDGE_BAD_FRAME, {});
        accept(rx, good, type, data);
        // End at every byte boundary, including half an escape sequence.
        for (size_t end = 1; end < good.size(); ++end) {
            for (size_t j = 0; j < end; ++j) assert(bridgeReceive(&rx, good[j]) == 0);
            ++cuts;
            accept(rx, good, type, data);
        }
    }
    const Bytes restart = frame(BRIDGE_HEARTBEAT, 0, {});
    for (uint8_t type : {BRIDGE_DATA, BRIDGE_SYSEX}) {
        for (unsigned i = 0; i <= 253; ++i) {
            if (i && i <= 64 && i % 4 == 0) continue;
            accept(rx, {BRIDGE_START, type, uint8_t(i)}, BRIDGE_BAD_FRAME, {});
            accept(rx, restart, BRIDGE_HEARTBEAT, {});
        }
        for (unsigned i = 2; i <= 253; ++i) {
            accept(rx, {BRIDGE_START, type, BRIDGE_ESCAPE, uint8_t(i)}, BRIDGE_BAD_FRAME, {});
            accept(rx, restart, BRIDGE_HEARTBEAT, {});
        }
    }
}

// Interpret MIDI status and event size independently of the production validator.
uint8_t expected(const uint8_t *packet) {
    const uint8_t cin = packet[0] & 15, s = packet[1], x = packet[2], y = packet[3];
    if ((packet[0] >> 4) > 1) return 0;
    if (cin == 15) return 1;
    if (cin == 5) return s == 246 || s == 247;
    if (cin == 4 || cin == 6 || cin == 7) {
        if (s > 127 && s != 240) return 0;
        if (cin == 6) return x == 247 ? 2 : 0;
        if (x > 127) return 0;
        return (cin == 4 ? y <= 127 : y == 247) ? 3 : 0;
    }
    if (x > 127) return 0;
    if (s == 241 || s == 243) return cin == 2 ? 2 : 0;
    if (s == 242) return cin == 3 && y < 128 ? 3 : 0;
    if (s < 128 || s >= 240 || s / 16 != cin) return 0;
    if (s >= 192 && s <= 223) return 2;
    return y < 128 ? 3 : 0;
}

void usbEvents() {
    constexpr uint8_t edges[] = {0, 1, 126, 127, 128, 240, 247, 248, 254, 255};
    for (unsigned header = 0; header < 256; ++header)
        for (unsigned status = 0; status < 256; ++status)
            for (uint8_t x : edges)
                for (uint8_t y : edges) {
                    const uint8_t packet[] = {uint8_t(header), uint8_t(status), x, y};
                    const uint8_t len = bridgeUsbMidiLength(packet);
                    assert(len == expected(packet));
                    ++events;
                    if (!len) ++rejected;
                }
}
} // namespace

int main() {
    recovery();
    usbEvents();
    std::printf("PASS %u intact frames, %u rejected frames, %u truncated prefixes recovered\n"
                "%u USB MIDI events checked, %u rejected as invalid\n",
                valid, bad, cuts, events, rejected);
}
