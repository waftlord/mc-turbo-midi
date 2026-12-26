// Host-only model of power loss while updating the 64-byte Thru journal.
#include "ThruSettings.h"

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>

namespace {
using Image = std::array<uint8_t, 64>;
static_assert(ThruSettings::size == 64, "Unexpected EEPROM footprint");
constexpr uint8_t commit = 0xa7;
unsigned transitions, edges, torn, flips, stable, edits, wraps;

bool legal(unsigned route) {
    return route < 64 && (route & 3) != 3;
}

Image blank() {
    Image image;
    image.fill(0xff);
    return image;
}

// Construct fixtures independently of the production serializer.
void record(Image &image, unsigned slot, uint8_t seq, uint8_t route) {
    const uint8_t bytes[] = {commit, 'M', 'T', 1, seq, uint8_t(~seq), route, uint8_t(~route)};
    for (unsigned i = 0; i < 8; ++i) image[slot * 8 + i] = bytes[i];
}

uint8_t boot(ThruSettings &settings, const Image &image) {
    const auto route = settings.load([&](uint8_t offset) {
        assert(offset < image.size());
        return image[offset];
    });
    assert(legal(route) && !settings.pending(route));
    return route;
}

uint8_t reboot(const Image &image) {
    ThruSettings fresh;
    return boot(fresh, image);
}

void idle(ThruSettings &settings, uint8_t route) {
    for (unsigned i = 0; i < 32; ++i) {
        assert(!settings.pending(route));
        settings.service(route, [](uint8_t, uint8_t) { assert(false && "stable update"); });
        ++stable;
    }
}

// Each service invocation has budget for at most one EEPROM byte. During
// ordinary transitions reboot before and after each write, and with every
// possible value in the one interrupted byte. The old slot must remain valid
// until the new record has its commit marker.
void tick(ThruSettings &settings, Image &image, uint8_t target, bool powerCuts) {
    unsigned calls = 0;
    settings.service(target, [&](uint8_t offset, uint8_t value) {
        assert(++calls == 1 && offset < image.size());
        if (!powerCuts) {
            image[offset] = value;
            return;
        }
        const uint8_t before = reboot(image);
        ++edges;
        for (unsigned partial = 0; partial < 256; ++partial) {
            image[offset] = partial;
            const uint8_t restored = reboot(image);
            assert(restored == before || restored == target);
            ++torn;
        }
        image[offset] = value;
        assert(reboot(image) == (offset % 8 == 0 && value == commit ? target : before));
        ++edges;
    });
}

void finish(ThruSettings &settings, Image &image, uint8_t route, bool cuts) {
    unsigned steps = 0;
    while (settings.pending(route)) {
        assert(++steps <= 32);
        tick(settings, image, route, cuts);
    }
    assert(reboot(image) == route);
    idle(settings, route);
}

void invalidRecords() {
    assert(reboot(blank()) == 0);
    assert(reboot(Image{}) == 0);
    for (unsigned candidate = 0; candidate < 256; ++candidate) {
        auto image = blank();
        record(image, 7, 255, 0x11);
        record(image, 0, 0, candidate);
        assert(reboot(image) == (legal(candidate) ? candidate : 0x11));
        if (!legal(candidate)) {
            ThruSettings settings;
            assert(boot(settings, image) == 0x11);
            assert(!settings.pending(candidate));
            settings.service(candidate, [](uint8_t, uint8_t) { assert(false && "invalid route written"); });
        }
    }
}

void singleBitErrors(const Image &image, unsigned newest, uint8_t current, uint8_t previous) {
    for (unsigned bit = 0; bit < image.size() * 8; ++bit) {
        Image copy = image;
        copy[bit / 8] ^= 1u << (bit % 8);
        assert(reboot(copy) == (bit / 64 == newest ? previous : current));
        ++flips;
    }
}

void matrix() {
    for (unsigned from = 0; from < 64; ++from) {
        if (!legal(from)) continue;
        auto empty = blank();
        ThruSettings initial;
        assert(boot(initial, empty) == 0);
        finish(initial, empty, from, true);

        auto isolated = blank();
        record(isolated, 7, 255, from);
        singleBitErrors(isolated, 7, from, 0);
        auto full = isolated;
        for (unsigned slot = 0; slot < 7; ++slot) record(full, slot, 248 + slot, slot * 4);
        singleBitErrors(full, 7, from, 24);
        // Exercise every pair of legal settings with a full journal at wrap.
        for (unsigned to = 0; to < 64; ++to) {
            if (!legal(to)) continue;
            Image image = full;
            ThruSettings settings;
            assert(boot(settings, image) == from);
            assert(settings.pending(to) == (from != to));
            finish(settings, image, to, true);
            if (to == from) assert(image == full);
            else {
                auto expected = full;
                record(expected, 0, 0, to);
                assert(image == expected);
            }
            ++transitions;
        }
    }
}

void continuousWrites() {
    auto image = blank();
    record(image, 0, 0, 0);
    ThruSettings settings;
    assert(boot(settings, image) == 0);
    for (unsigned step = 1; step <= 1024; ++step) {
        // Alternate saves with explicit all-off to guard against resurrecting
        // an older active route, including at every sequence rollover.
        const uint8_t target = step & 1 ? uint8_t((step * 13) & 0x3d) : 0;
        auto expected = image;
        record(expected, step % 8, uint8_t(step), target);
        finish(settings, image, target, true);
        assert(expected == image);
        if (step % 256 == 0) ++wraps;
    }
}

void rapidEdits() {
    auto image = blank();
    ThruSettings settings;
    assert(boot(settings, image) == 0);
    uint32_t state = 0x0123f00du;
    for (unsigned burst = 0; burst < 2048; ++burst) {
        uint8_t target = 0, saved = reboot(image), snapshot = 0;
        unsigned remaining = 0;
        for (unsigned edit = 0; edit < 64; ++edit) {
            state = 1664525u * state + 1013904223u;
            target = (state >> 24) & 63;
            if (!legal(target)) target = 0;
            // Every new snapshot has one invalidate, seven payload writes
            // and one commit. Later edits must leave that snapshot intact.
            if (!remaining && target != saved) {
                snapshot = target;
                remaining = 9;
            }
            tick(settings, image, target, false);
            if (remaining && !--remaining) saved = snapshot;
            assert(reboot(image) == saved);
            assert(settings.pending(target) == (remaining != 0 || target != saved));
            ++edits;
        }
        // Some edits stop on an explicit clear during an incomplete save.
        if (burst % 2 == 0) target = 0;
        finish(settings, image, target, false);
        assert(boot(settings, image) == target);
    }
}
} // namespace

int main() {
    invalidRecords();
    matrix();
    continuousWrites();
    rapidEdits();
    std::printf("PASS 48 routes, %u transitions, 256 candidate values, %u sequence wraps\n",
                transitions, wraps);
    std::printf("%u pre/post-write reboots, %u interrupted-byte reboots, %u single-bit flips\n",
                edges, torn, flips);
    std::printf("%u rapid edits, %u stable polls without a write\n", edits, stable);
}
