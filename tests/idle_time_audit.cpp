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
unsigned requests = 0;
bool send(const uint8_t *bytes, uint8_t length) {
    if (length == 8 && bytes[0] == 0xf0 && bytes[6] == 0x10) ++requests;
    return true;
}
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

void confirm(TurboLink &link, uint32_t start, bool loader) {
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

void settle(TurboLink &link, uint32_t start, bool loader) {
    link.setLimit(4, start);
    link.tick(start);
    confirm(link, start, loader);
}

enum class Peer { Normal, Sensing, DataTraffic, ClockOnly, OrphanData, SilentPeer, SilentLoader };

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
            if (peer == Peer::DataTraffic) link.noteWireProgress(now, false);
            if (peer == Peer::ClockOnly) { link.noteWireProgress(now, false); link.observeDinByte(0xf8, now); }
            if (peer == Peer::OrphanData) { link.noteWireProgress(now, false); link.observeDinByte(1, now); }
        }
        link.tick(now);
        const bool missingSense = peer == Peer::SilentPeer;
        const uint8_t expected = peer == Peer::Normal || (missingSense && elapsed > 450) ? 1 : 4;
        assert(link.speed() == expected && wireRate == expected);
        assert(link.busy() == (missingSense && elapsed == 450));
    }
}

void liveFaultAndQuietLoss() {
    constexpr uint32_t start = 0xffffff00u;
    wireRate = 1;
    TurboLink link(send, idle, rate, report);
    settle(link, start, false);
    const unsigned initial = requests;
    assert(!link.reportTransportError(start + 100, true));
    assert(link.speed() == 4 && wireRate == 4 && !link.busy() && link.pauseOutput());
    assert(!link.pausePayload()); // clean incoming messages remain receivable
    link.tick(start + 350); // one lost FE plus scheduling jitter exceeds 300 ms
    assert(wireRate == 4 && link.pauseOutput());
    link.noteWireProgress(start + 360, true);
    link.tick(start + 600);
    assert(wireRate == 4 && !link.pauseOutput() && link.lastFallback() == TurboLink::Fallback::None);

    // A new fault followed by real silence still expires, without extending
    // the last good wire timestamp or repeatedly probing an absent instrument.
    assert(!link.reportTransportError(start + 650, true));
    link.tick(start + 760);
    assert(wireRate == 4 && link.pauseOutput());
    link.tick(start + 761);
    assert(link.recovering());
    link.tick(start + 762);
    assert(wireRate == 1 && !link.busy() && !link.pauseOutput());
    assert(link.lastFallback() == TurboLink::Fallback::UartError);
    for (uint32_t elapsed = 800; elapsed <= 1000000; elapsed += 100) link.tick(start + elapsed);
    assert(requests == initial && wireRate == 1);
    settle(link, start + 1100000, false); // explicit host/button request
    assert(wireRate == 4 && requests == initial + 1);
}

void lateKeepaliveWithoutFault() {
    wireRate = 1;
    TurboLink link(send, idle, rate, report);
    settle(link, 0, false);
    link.tick(350);
    assert(wireRate == 4 && !link.busy());
    link.noteWireProgress(360, true);
    link.tick(700);
    assert(wireRate == 4 && !link.busy());
    link.tick(761);
    link.tick(762);
    assert(wireRate == 1 && link.lastFallback() == TurboLink::Fallback::PeerTimeout);
}

void validDataAndRepeatedFaults() {
    wireRate = 1;
    TurboLink link(send, idle, rate, report);
    settle(link, 0, false);
    for (uint32_t now = 50; now <= 1000; now += 25) {
        if (now % 100 == 0) link.noteWireProgress(now, false);
        if (now == 175 || now == 425) assert(!link.reportTransportError(now, true));
        link.tick(now);
        assert(link.speed() == 4 && wireRate == 4 && !link.busy());
    }
    assert(!link.pauseOutput() && link.lastFallback() == TurboLink::Fallback::None);
    for (uint32_t now = 1050; now <= 1400; now += 50) {
        assert(!link.reportTransportError(now, true));
        link.tick(now);
        assert(wireRate == 4);
    }
    link.tick(1401);
    link.tick(1402);
    assert(wireRate == 1 && !link.busy() && link.lastFallback() == TurboLink::Fallback::UartError);
}
}

int main() {
    for (Peer peer : {Peer::Normal, Peer::Sensing, Peer::DataTraffic, Peer::ClockOnly, Peer::OrphanData, Peer::SilentPeer, Peer::SilentLoader})
        soak(peer);
    std::puts("72 simulated hours across wrap: silent 1x stable, sensing, data, clock, orphan bytes and loader at 4x, "
              "silent peer returned to 1x.");

    // Reuse the same state machine across all peer resets, including wrap.
    uint32_t start = 0xffff0000u;
    wireRate = 1;
    TurboLink link(send, idle, rate, report);
    for (unsigned attempt = 0; attempt < 1000; ++attempt, start += 1000) {
        settle(link, start, false);
        link.tick(start + 430); // 400 ms after final-rate FE
        assert(link.speed() == 4 && !link.busy());
        link.tick(start + 431);
        assert(link.recovering());
        link.tick(start + 432);
        assert(link.speed() == 1 && wireRate == 1 && !link.busy());
    }
    std::puts("1000 same-instance 4x negotiations and silent losses: every drained link returned to 1x.");

    settle(link, start, false);
    txDrained = false;
    link.tick(start + 431);
    link.setLimit(1, start + 440);
    link.tick(start + 530);
    assert(link.recovering() && link.pauseOutput() && wireRate == 4);
    link.tick(start + 531);
    assert(!link.busy() && link.speed() == 1 && wireRate == 1);
    std::puts("Stuck TX-drain indication released automatically after 100 ms.");
    txDrained = true;
    lateKeepaliveWithoutFault();
    liveFaultAndQuietLoss();
    validDataAndRepeatedFaults();
    std::puts("Live faults kept baud and recovered on fresh activity; real loss returned quietly to 1x, "
              "including timer wrap and repeated errors.");
}
