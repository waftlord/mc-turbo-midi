// Deterministic host-side test. No MIDI ports, AVR images or hardware needed.
// c++ -std=c++11 -O2 -Wall -Wextra -Werror -pedantic -Isrc -fsanitize=undefined,bounds -fno-sanitize-recover=all tests/thru_stress.cpp -o /tmp/thru_stress
#include "MidiPacketizer.h"
#include "Thru.h"

#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdlib>
#include <deque>
#include <iostream>

namespace {
using Event = std::array<uint8_t, 3>;
struct {
    uint64_t operations, bytes, polls, changes, resets, clears, silentChecks;
    uint64_t forwarded, retriggers, zeroVelocity, realtime, filteredMode;
    uint64_t noteCleanup, pedalCleanup, fifoFull, overlapsFull, reserved;
} totals = {};
uint32_t seed, step;
unsigned direction;

void check(bool ok, const char *property, int line) {
    if (ok) return;
    std::cerr << "Failure at line " << line << " (" << property << "), seed "
              << seed << ", step " << step << ", direction " << direction
              << ", operation " << totals.operations << '\n';
    std::exit(1);
}
#define CHECK(condition) check((condition), #condition, __LINE__)

// Use a fixed generator and explicit range reduction for reproducible traces
// across standard libraries and optimization levels.
struct Random {
    uint32_t state;
    unsigned operator()(unsigned limit) {
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        return state % limit;
    }
};

bool pedal(const Event &e) {
    return e[0] >= 0xb0 && (e[1] == 64 || e[1] == 66 || e[1] == 69);
}
bool attack(const Event &e) { return (e[0] >> 4) == 9 && e[2] > 0; }
unsigned address(const Event &e) { return (e[0] % 16) * 128 + e[1]; }

// The reference side uses independent stock USB packetizers for the two
// categories. Output is observed as a receiver would see it, using counters
// per channel/key rather than the firmware's bitmaps and retrigger list.
struct Trial {
    ThruRoute route;
    MidiPacketizer notes, cc;
    std::deque<Event> expected;
    std::array<unsigned, 2048> held = {};
    std::array<bool, 2048> down = {};
    unsigned keys = 0, voices = 0, switches = 0;
    unsigned owedNotes = 0, owedPedals = 0;
    unsigned flags = 0;
    bool warning = false;

    bool pending() const { return !expected.empty() || owedNotes || owedPedals; }
    void verify() const {
        CHECK(route.pending() == pending());
        CHECK(route.warning() == warning);
        CHECK(voices >= keys && voices - keys <= 64);
        CHECK(expected.size() <= 64);
    }
    void abandon(bool overload) {
        expected.clear();
        notes.reset();
        cc.reset();
        owedNotes = voices;
        owedPedals = switches;
        warning |= overload;
    }
    void reset() {
        ++totals.operations;
        ++totals.resets;
        route.reset();
        abandon(false);
        verify();
    }
    void clear() {
        ++totals.operations;
        ++totals.clears;
        route.clearWarning();
        warning = false;
        verify();
    }
    void configure(unsigned next) {
        ++totals.operations;
        ++totals.changes;
        route.configure(next & 1, next & 2);
        if ((flags ^ next) & 1) notes.reset();
        if ((flags ^ next) & 2) cc.reset();
        const unsigned off = flags & ~next;
        if (off) {
            if (off & 1) owedNotes = voices;
            owedPedals = switches;
            expected.erase(std::remove_if(expected.begin(), expected.end(),
                [next](const Event &e) {
                    return pedal(e) || !(next & (e[0] < 0xb0 ? 1 : 2));
                }), expected.end());
        }
        flags = next;
        verify();
    }
    void byte(uint8_t value) {
        ++totals.operations;
        ++totals.bytes;
        if (value >= 0xf8) ++totals.realtime;
        route.accept(value);
        Event e = {};
        if (flags & 1) {
            notes.accept(value, 0, [&](const uint8_t *packet) {
                if (packet[0] == 8 || packet[0] == 9)
                    std::copy(packet + 1, packet + 4, e.begin());
            });
        }
        if (flags & 2) {
            cc.accept(value, 0, [&](const uint8_t *packet) {
                if (packet[0] != 11) return;
                if (packet[2] < 120) std::copy(packet + 1, packet + 4, e.begin());
                else ++totals.filteredMode;
            });
        }
        if (e[0]) {
            const bool release = e[0] < 0xb0 ? !attack(e) : pedal(e) && e[2] < 64;
            const unsigned limit = release ? 64 : 56;
            if (expected.size() >= limit) {
                ++totals.fifoFull;
                abandon(true);
            } else {
                if (expected.size() >= 56) ++totals.reserved;
                expected.push_back(e);
            }
        }
        verify();
    }
    void message(uint8_t status, uint8_t key, uint8_t value) {
        byte(status);
        byte(key);
        byte(value);
    }
    bool pop() {
        ++totals.operations;
        ++totals.polls;
        uint8_t bytes[5] = {0x55, 0xff, 0xff, 0xff, 0xaa};
        const bool result = route.pop(bytes + 1);
        CHECK(bytes[0] == 0x55 && bytes[4] == 0xaa);
        CHECK(result == pending());
        if (!result) {
            verify();
            return false;
        }
        const Event e = {{bytes[1], bytes[2], bytes[3]}};
        CHECK(e[1] < 128 && e[2] < 128);
        const unsigned id = address(e);
        if (!owedPedals && !owedNotes && attack(expected.front()) &&
            held[address(expected.front())] && voices - keys == 64) {
            ++totals.overlapsFull;
            abandon(true);
        }
        // Cleanup may choose any outstanding channel/key. It must never
        // manufacture a release for another source or replay an old attack.
        if (owedPedals) {
            CHECK((e[0] >> 4) == 11 && pedal(e) && down[id] && e[2] == 0);
            --owedPedals;
            ++totals.pedalCleanup;
        } else if (owedNotes) {
            CHECK((e[0] >> 4) == 8 && held[id] && e[2] == 0);
            --owedNotes;
            ++totals.noteCleanup;
        } else {
            CHECK(!expected.empty() && e == expected.front());
            expected.pop_front();
            ++totals.forwarded;
        }
        if (attack(e)) {
            if (held[id]++) ++totals.retriggers;
            else ++keys;
            ++voices;
        } else if (e[0] < 0xb0) {
            if ((e[0] >> 4) == 9) ++totals.zeroVelocity;
            if (held[id]) {
                --voices;
                if (!--held[id]) --keys;
            }
        } else if (pedal(e) && down[id] != (e[2] >= 64)) {
            down[id] = !down[id];
            if (down[id]) ++switches;
            else --switches;
        }
        verify();
        return true;
    }
    void drain() {
        unsigned events = 0;
        while (pop()) CHECK(++events <= 2048 + 64 + 48 + 64);
    }
    void silence() {
        configure(0);
        drain();
        CHECK(!keys && !voices && !switches);
        for (unsigned count : held) CHECK(count == 0);
        for (bool active : down) CHECK(!active);
        ++totals.silentChecks;
    }
};

// Maximal occupied state with randomized overlaps. Start cleanup, interrupt
// it with new messages, retrigger overflow, resets and route changes.
void fullKeyboard(Trial &trial, Random &random) {
    trial.configure(3);
    for (unsigned i = 0; i < 2048; ++i) {
        trial.message(0x90 + i / 128, i % 128, 1 + random(127));
        trial.pop();
    }
    for (unsigned i = 0; i < 64; ++i) {
        const uint8_t status = 0x90 + random(16);
        const uint8_t key = random(128);
        trial.message(status, key, 1 + random(127));
        trial.pop();
    }
    for (unsigned ch = 0; ch < 16; ++ch) {
        for (auto controller : {64, 66, 69}) {
            trial.message(0xb0 + ch, controller, 64 + random(64));
            trial.pop();
        }
    }
    CHECK(trial.keys == 2048 && trial.voices == 2112 && trial.switches == 48);
    const uint8_t extra = 0x90 + random(16);
    trial.message(extra, random(128), 100);
    trial.pop();
    CHECK(trial.warning);
    for (unsigned i = 0; i < 400; ++i) {
        if (!random(20)) trial.reset();
        if (!random(12)) trial.configure(random(4));
        const uint8_t status = 0x90 + random(16);
        const uint8_t key = random(128);
        trial.message(status, key, random(128));
        trial.pop();
    }
    trial.silence();
    trial.clear();
}

void exercise(Trial &trial, Random &random) {
    const unsigned action = random(100);
    if (action < 29) {
        // Arbitrary bytes can interrupt a prior status or partial message.
        for (unsigned n = random(12) + 1; n; --n) trial.byte(random(256));
    } else if (action < 55) {
        // Bias toward repeated keys and pedals but exercise all channels.
        const unsigned kind = random(5);
        const uint8_t status = kind < 2 ? 0x90 : kind == 2 ? 0x80 : 0xb0;
        trial.byte(status + random(16));
        const uint8_t pedals[] = {64, 66, 69};
        for (unsigned n = 1 + random(8); n; --n) {
            if (!random(3)) trial.byte(0xf8 + random(8));
            if (kind == 4) trial.byte(pedals[random(3)]);
            else trial.byte(kind == 0 ? 60 : random(128));
            if (!random(8)) trial.configure(random(4));
            if (!random(4)) trial.byte(0xf8 + random(8));
            trial.byte(!random(5) ? 0 : random(128));
        }
    } else if (action < 70) {
        for (unsigned n = 1 + random(8); n; --n) trial.pop();
    } else if (action < 80) {
        trial.drain();
    } else if (action < 89) {
        trial.configure(random(4));
    } else if (action < 92) {
        trial.reset();
    } else if (action < 95) {
        trial.clear();
    } else if (action < 99) {
        // Force pressure while the destination cannot drain. Exercise all
        // eight release-only slots and both sides of the drop threshold.
        trial.configure(3);
        const unsigned length = 54 + random(16);
        for (unsigned i = 0; i < length; ++i) {
            const bool release = i >= 56 && random(8);
            const uint8_t status = (release ? 0x80 : 0x90) + random(16);
            trial.message(status, random(128), 99);
        }
    } else {
        trial.silence();
    }
}
} // namespace

int main() {
    for (seed = 1; seed <= 32; ++seed) {
        Random random{seed * 2654435761u};
        Trial pair[2];
        step = 0;
        for (direction = 0; direction < 2; ++direction) fullKeyboard(pair[direction], random);
        for (step = 1; step <= 100000; ++step) {
            direction = random(2);
            exercise(pair[direction], random);
            pair[1 - direction].verify();
        }
        for (direction = 0; direction < 2; ++direction) pair[direction].silence();
    }
    CHECK(totals.operations > 10000000 && totals.overlapsFull >= 64);
    CHECK(totals.fifoFull && totals.reserved && totals.retriggers && totals.zeroVelocity);
    CHECK(totals.operations == totals.bytes + totals.polls + totals.changes + totals.resets + totals.clears);
    std::cout << "PASS 32 seeds, 3200000 interleaved actions, 64 full keyboards\n"
              << totals.operations << " operations: " << totals.bytes << " bytes, "
              << totals.polls << " pop attempts, " << totals.changes << " configurations, "
              << totals.resets << " resets, " << totals.clears << " warning clears\n"
              << totals.forwarded << " FIFO events including " << totals.retriggers
              << " retriggers and " << totals.zeroVelocity << " velocity-zero releases\n"
              << totals.realtime << " realtime bytes and " << totals.filteredMode
              << " channel-mode messages filtered\n"
              << totals.fifoFull << " FIFO overflows, " << totals.overlapsFull
              << " overlap overflows, " << totals.reserved << " reserved-slot admissions\n"
              << totals.noteCleanup << " note releases and " << totals.pedalCleanup
              << " pedal releases during cleanup, " << totals.silentChecks
              << " silence checks, 0 stranded\n";
}
