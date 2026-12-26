#include "MidiPacketizer.h"
#include "Thru.h"

#include <cassert>
#include <cstdint>
#include <initializer_list>
#include <vector>

namespace {
using Bytes = std::vector<uint8_t>;

void feed(ThruRoute &route, std::initializer_list<uint8_t> bytes) {
    for (auto byte : bytes) route.accept(byte);
}

Bytes drain(ThruRoute &route) {
    Bytes result;
    uint8_t out[3];
    while (route.pending()) {
        assert(route.pop(out));
        result.insert(result.end(), out, out + 3);
        assert(result.size() <= 3 * (2048 + 64 + 48 + 64));
    }
    assert(!route.pop(out));
    return result;
}

void expect(ThruRoute &route, std::initializer_list<uint8_t> bytes) {
    assert(drain(route) == Bytes(bytes));
}

void testFiltering() {
    ThruRoute route;
    feed(route, {0x90, 60, 100, 0xb0, 8, 77});
    expect(route, {});
    route.configure(true, true);
    feed(route, {60, 100, 0xf8, 0x9f, 0xfa, 127, 0xfb, 1, 0xfc, 127, 0xfe, 0,
                 0x80, 0xff, 64, 45, 0xb2, 119, 100, 120, 70, 123, 0, 127, 127,
                 0, 1, 99, 5, 98, 6, 6, 7, 38, 8});
    expect(route, {0x9f, 127, 1, 0x9f, 127, 0, 0x80, 64, 45,
                   0xb2, 119, 100, 0xb2, 0, 1, 0xb2, 99, 5, 0xb2, 98, 6,
                   0xb2, 6, 7, 0xb2, 38, 8});
    feed(route, {0x90, 42, 0xf0, 0, 0x20, 0x3c, 0, 0, 0x10, 0xf8, 0xf7, 30, 40});
    for (auto status : {0xa1, 0xca, 0xd5, 0xea, 0xf1, 0xf2, 0xf3, 0xf4, 0xf5, 0xf6, 0xf7}) {
        feed(route, {0x90, 70, uint8_t(status), 5, 6, 7, 8});
    }
    expect(route, {});
    route.reset();
    expect(route, {});
    assert(!route.warning());
}

void testSwitches() {
    ThruRoute route;
    route.configure(true, false);
    feed(route, {0x90, 10, 55, 11, 77, 10});
    expect(route, {0x90, 10, 55, 0x90, 11, 77});
    route.configure(true, true);
    feed(route, {0, 11});
    route.configure(true, false);
    feed(route, {0, 0xb0, 1});
    expect(route, {0x90, 10, 0, 0x90, 11, 0});
    route.configure(true, true);
    feed(route, {99, 2, 3, 0xb1, 1, 2, 3});
    route.configure(false, true);
    feed(route, {4, 0x90, 60});
    route.configure(true, true);
    feed(route, {100, 61, 101});
    expect(route, {0xb1, 1, 2, 0xb1, 3, 4});
    // None of the previous keys should need cleanup.
    route.reset();
    expect(route, {});

    feed(route, {0x91, 12, 55, 0xb3, 64, 127});
    expect(route, {0x91, 12, 55, 0xb3, 64, 127});
    feed(route, {0xb3, 8, 55, 0x90, 42, 55, 0xb0, 66, 127, 12, 14});
    route.configure(false, true);
    // The two pending musical CCs are still enabled. The queued Note On
    // and pedal down were never sent, so there is no release for either.
    expect(route, {0xb3, 64, 0, 0x81, 12, 0, 0xb3, 8, 55, 0xb0, 12, 14});
    route.configure(true, true);
    feed(route, {0x9f, 42, 55, 0xb1, 64, 64});
    expect(route, {0x9f, 42, 55, 0xb1, 64, 64});
    feed(route, {0xb1, 11, 25, 0x9f, 43, 77});
    route.configure(true, false);
    expect(route, {0xb1, 64, 0, 0x9f, 43, 77});
    route.configure(false, false);
    route.configure(true, true);
    feed(route, {0x90, 60, 80});
    expect(route, {0x8f, 42, 0, 0x8f, 43, 0, 0x90, 60, 80});
}

void testFaultsAndReleases() {
    ThruRoute route;
    route.configure(true, true);
    feed(route, {0x91, 64, 10, 64, 11, 64, 12, 0x90, 64, 13, 64, 14,
                 0x91, 64, 0, 0x80, 64, 5, 0x9f, 127, 1,
                 0xbf, 64, 64, 66, 127, 69, 65, 66, 63});
    assert(drain(route).size() == 12 * 3);
    feed(route, {0x90, 12, 100, 13});
    route.reset();
    feed(route, {44, 14, 45});
    uint8_t out[3];
    assert(route.pop(out) && out[0] == 0xbf && out[1] == 64 && out[2] == 0);
    route.reset();
    route.configure(false, false);
    route.reset();
    expect(route, {0xbf, 69, 0, 0x81, 64, 0, 0x80, 64, 0, 0x81, 64, 0, 0x8f, 127, 0});
    route.configure(true, true);
    route.reset();
    feed(route, {0x90, 41, 45, 41, 0});
    expect(route, {0x90, 41, 45, 0x90, 41, 0});
    route.reset();
    expect(route, {});
}

void testEveryKey() {
    ThruRoute route;
    route.configure(true, true);
    uint8_t out[3];
    for (uint8_t channel = 0; channel < 16; ++channel) {
        route.accept(0x90 | channel);
        for (uint8_t key = 0; key < 128; ++key) {
            feed(route, {key, 80});
            assert(route.pop(out) && out[0] == (0x90 | channel) && out[1] == key);
        }
        feed(route, {uint8_t(0xb0 | channel), 64, 127, 66, 127, 69, 127});
        assert(drain(route).size() == 9);
    }
    assert(!route.warning());
    route.configure(false, false);
    for (auto pedal : {64, 66, 69}) {
        for (uint8_t channel = 0; channel < 16; ++channel) {
            assert(route.pop(out) && out[0] == (0xb0 | channel) && out[1] == pedal && !out[2]);
        }
    }
    for (uint8_t channel = 0; channel < 16; ++channel) {
        for (uint8_t key = 0; key < 128; ++key) {
            assert(route.pop(out) && out[0] == (0x80 | channel) && out[1] == key && !out[2]);
        }
    }
    expect(route, {});
}

void testOverload() {
    ThruRoute route;
    route.configure(true, true);
    feed(route, {0xb3, 64, 127, 0x9e, 62, 127});
    expect(route, {0xb3, 64, 127, 0x9e, 62, 127});
    for (uint8_t i = 0; i < 57; ++i) feed(route, {0x90, i, 100});
    assert(route.warning());
    // No queued attacks replay when the destination is unblocked.
    expect(route, {0xb3, 64, 0, 0x8e, 62, 0});
    route.clearWarning();
    assert(!route.warning());
    for (uint8_t i = 0; i < 56; ++i) feed(route, {0xb0, 1, i});
    for (uint8_t i = 0; i < 8; ++i) feed(route, {0x90, i, 0});
    assert(!route.warning() && drain(route).size() == 64 * 3);
    for (uint8_t i = 0; i < 65; ++i) feed(route, {0x80, i, 100});
    assert(route.warning());
    expect(route, {});
    route.clearWarning();
    for (uint8_t i = 0; i < 65; ++i) {
        feed(route, {0x9f, 127, 127});
        expect(route, {0x9f, 127, 127});
    }
    feed(route, {0x9f, 127, 127});
    for (uint8_t i = 0; i < 65; ++i) {
        uint8_t out[3];
        assert(route.pop(out) && out[0] == 0x8f && out[1] == 127 && out[2] == 0);
    }
    assert(route.warning() && !route.pending());
}

void testWrapAndIsolation() {
    ThruRoute a, b;
    a.configure(true, true);
    b.configure(true, true);
    for (uint8_t i = 0; i < 61; ++i) {
        feed(a, {0xb0, 8, i});
        expect(a, {0xb0, 8, i});
    }
    // Queue head near the end of the ring. Remove only unsent notes.
    feed(a, {0x90, 61, 100, 0xb0, 99, 10, 98, 11, 0x90, 62, 100,
             0xb0, 6, 12, 38, 13, 0x80, 62, 0});
    feed(b, {0x90, 61, 100, 61, 101, 62, 102});
    expect(b, {0x90, 61, 100, 0x90, 61, 101, 0x90, 62, 102});
    a.configure(false, true);
    expect(a, {0xb0, 99, 10, 0xb0, 98, 11, 0xb0, 6, 12, 0xb0, 38, 13});
    a.reset();
    expect(a, {});
    feed(b, {61, 0, 62, 0});
    expect(b, {0x90, 61, 0, 0x90, 62, 0});
    b.configure(false, false);
    expect(b, {0x80, 61, 0});
}

void testReferenceParser() {
    // Compare the local filter with the USB parser over running status,
    // interrupted messages and long streams across FIFO wraps.
    for (uint8_t flags = 0; flags < 4; ++flags) {
        ThruRoute route;
        route.configure(flags & 1, flags & 2);
        MidiPacketizer parser;
        uint32_t seed = 0x12456789;
        for (uint16_t block = 0; block < 400; ++block) {
            Bytes expected;
            for (uint8_t i = 0; i < 96; ++i) {
                seed = seed * 1664525UL + 1013904223UL;
                uint8_t byte = seed >> 24;
                if (i % 3) byte &= 127;
                route.accept(byte);
                parser.accept(byte, 0, [&](const uint8_t *event) {
                    if (((flags & 1) && (event[0] == 8 || event[0] == 9)) ||
                        ((flags & 2) && event[0] == 11 && event[2] < 120)) {
                        expected.insert(expected.end(), event + 1, event + 4);
                    }
                });
            }
            assert(drain(route) == expected);
            assert(!route.warning());
            route.reset();
            drain(route);
            parser.reset();
        }
    }
}
} // namespace

int main() {
    testFiltering();
    testSwitches();
    testFaultsAndReleases();
    testEveryKey();
    testOverload();
    testWrapAndIsolation();
    testReferenceParser();
}
