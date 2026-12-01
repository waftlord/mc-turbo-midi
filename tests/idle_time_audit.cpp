// Accelerated recovery regression for the production TurboLink timers.
// The harness supplies decoded bytes and controls the TX-drain indication.
#include "TurboLink.h"

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <initializer_list>
#include <vector>

namespace {
uint8_t wireRate;
bool txDrained = true;
bool send(const uint8_t *, uint8_t) { return true; }
bool idle() { return txDrained; }
void rate(uint8_t value) { wireRate = value; }
void report(uint8_t) {}

void receive(TurboLink &link, uint32_t now, std::initializer_list<uint8_t> body) {
    std::vector<uint8_t> frame{0xf0, 0, 0x20, 0x3c, 0, 0};
    frame.insert(frame.end(), body.begin(), body.end());
    frame.push_back(0xf7);
    for (uint8_t byte : frame) link.observeDinByte(byte, now);
    assert(link.receive(frame.data(), frame.size(), now));
}

void settle(TurboLink &link, uint32_t start, bool loader) {
    link.setLimit(4, start);
    link.tick(start);
    if (loader) receive(link, start + 4, {0x11, 0x7f, 0, 0, 0});
    else receive(link, start + 4, {0x11, 0x25, 0, 0x25, 0});
    link.tick(start + 4);
    receive(link, start + 8, {0x13});
    link.tick(start + 8);
    receive(link, start + 12, {0x15, 0x55, 0x55, 0x55, 0x55, 0, 0, 0, 0});
    link.tick(start + 12);
    receive(link, start + 16, {0x17});
    link.tick(start + 26);
    if (loader) {
        link.tick(start + 327);
        receive(link, start + 331, {0x11, 0x7f, 0, 0, 0});
    } else {
        link.observeDinByte(0xfe, start + 30);
    }
    assert(link.speed() == 4 && wireRate == 4 && !link.busy());
}

enum class Peer { Normal, Sensing, ClockOnly, OrphanData, SilentLoader };

void soak(Peer peer) {
    constexpr uint32_t start = 0xffff8000u;
    constexpr uint32_t duration = 72ul * 60 * 60 * 1000;
    wireRate = 1;
    TurboLink link(send, idle, rate, report);
    if (peer != Peer::Normal) settle(link, start, peer == Peer::SilentLoader);
    const uint32_t firstTick = peer == Peer::SilentLoader ? 350 : 50;
    for (uint32_t elapsed = firstTick; elapsed <= duration; elapsed += 25) {
        const uint32_t now = start + elapsed;
        if (elapsed % 150 == 0) {
            if (peer == Peer::Sensing) {
                link.noteWireProgress(now, true);
                link.observeDinByte(0xfe, now);
            }
            if (peer == Peer::ClockOnly) link.observeDinByte(0xf8, now);
            if (peer == Peer::OrphanData) link.observeDinByte(1, now);
        }
        link.tick(now);
        const bool missingSense = peer == Peer::ClockOnly || peer == Peer::OrphanData;
        const uint8_t expected = peer == Peer::Normal || (missingSense && elapsed > 350) ? 1 : 4;
        assert(link.speed() == expected && wireRate == expected);
        assert(link.busy() == (missingSense && elapsed == 350));
    }
}
}

int main() {
    for (Peer peer : {Peer::Normal, Peer::Sensing, Peer::ClockOnly, Peer::OrphanData, Peer::SilentLoader})
        soak(peer);
    std::puts("72 simulated hours across wrap: silent 1x stable, sensing peer and loader at 4x, "
              "clock-only and orphan input returned to 1x.");

    // Reuse the same state machine across all peer resets, including wrap.
    uint32_t start = 0xffff0000u;
    wireRate = 1;
    TurboLink link(send, idle, rate, report);
    for (unsigned attempt = 0; attempt < 1000; ++attempt, start += 1000) {
        settle(link, start, false);
        link.tick(start + 330); // 300 ms after final-rate FE
        assert(link.speed() == 4 && !link.busy());
        link.tick(start + 331);
        assert(link.recovering());
        link.tick(start + 332);
        assert(link.speed() == 1 && wireRate == 1 && !link.busy());
    }
    std::puts("1000 same-instance 4x negotiations and silent losses: every drained link returned to 1x.");

    settle(link, start, false);
    txDrained = false;
    link.tick(start + 331);
    link.setLimit(1, start + 340);
    link.tick(start + 430);
    assert(link.recovering() && link.pausePayload() && wireRate == 4);
    link.tick(start + 431);
    assert(!link.busy() && link.speed() == 1 && wireRate == 1);
    std::puts("Stuck TX-drain indication released automatically after 100 ms.");
}
