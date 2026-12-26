#pragma once

#include <stdint.h>

// One foreground route per DIN input. The caller supplies fresh bytes, including
// status boundaries, and pops only when the opposite DIN can take a full event.
// Realtime, host credits, baud transitions and transmission stay outside here.
class ThruRoute {
public:
    void configure(bool notes, bool cc) {
        if (notes == notes_ && cc == cc_) return;
        const bool stopNotes = notes_ && !notes;
        const bool stopCC = cc_ && !cc;
        notes_ = notes;
        cc_ = cc;

        // Keep a half-received release (and running status) for a category
        // that stays enabled. A newly enabled category needs a fresh status.
        if (status_ && !(isCC(status_) ? cc : notes)) status_ = 0;
        if (!stopNotes && !stopCC) return;

        // Compact in FIFO order. A queued pedal press must not re-latch notes
        // just released by disabling Notes while CC stays enabled.
        uint8_t kept = 0;
        for (uint8_t i = 0; i < count_; ++i) {
            const Event &event = at(i);
            if (isCC(event.status) ? stopCC || isPedal(event.key) : stopNotes) continue;
            at(kept++) = event;
        }
        count_ = kept;
        release(stopNotes);
    }

    void accept(uint8_t byte) {
        if (byte & 0x80) {
            if (byte >= 0xf8) return;
            const bool note = (byte & 0xe0) == 0x80;
            status_ = (note && notes_) || (isCC(byte) && cc_) ? byte : 0;
            first_ = 0xff;
            return;
        }
        if (!status_) return;
        if (first_ == 0xff) {
            first_ = byte;
            return;
        }
        const Event event{status_, first_, byte};
        first_ = 0xff;
        if (isCC(status_) && event.key >= 120) return;

        // Keep the last few slots for releases without overtaking earlier
        // attacks. A blocked link must never replay a full FIFO of old notes.
        if (count_ >= capacity - reserve &&
            (count_ == capacity || !isRelease(event))) {
            overflow();
            return;
        }
        at(count_++) = event;
    }

    // Call on input loss, a baud change or a stalled destination. Preserve
    // releases owed for messages already committed to the transmitter.
    void reset() {
        status_ = 0;
        count_ = 0;
        release(true);
    }

    bool pending() const { return count_ || releaseNotes_ || releasePedals_; }
    bool warning() const { return warning_; }
    void clearWarning() { warning_ = false; }

    bool pop(uint8_t *out) {
        if (releasePedals_ || releaseNotes_) return cleanup(out);
        if (!count_) return false;
        const Event &event = at(0);
        head_ = (head_ + 1) & (capacity - 1);
        --count_;

        const uint8_t channel = event.status & 15;
        if (isCC(event.status)) {
            if (isPedal(event.key)) {
                uint16_t &held = pedals_[pedalIndex(event.key)];
                if (event.value >= 64) held |= bit(channel);
                else held &= ~bit(channel);
            }
        } else if (isRelease(event)) {
            noteOff(channel, event.key);
        } else if (!noteOn(channel, event.key)) {
            // Another retrigger could not be accounted for. Do not transmit
            // it. The exhausted table proves there are notes to release.
            overflow();
            return cleanup(out);
        }
        return emit(out, event.status, event.key, event.value);
    }

private:
    struct Event { uint8_t status, key, value; };
    static constexpr uint8_t capacity = 64, reserve = 8, extraVoices = 64;
    Event queue_[capacity] = {};
    uint8_t head_ = 0, count_ = 0;
    uint8_t status_ = 0, first_ = 0;
    bool notes_ = false, cc_ = false, warning_ = false;
    bool releaseNotes_ = false, releasePedals_ = false;

    // One bit per channel/key, plus a sparse list for overlapping attacks.
    // The two index levels bound the work to find each pending release.
    uint8_t held_[16][16] = {};
    uint16_t groups_[16] = {};
    uint16_t channels_ = 0;
    uint16_t extra_[extraVoices] = {};
    uint8_t extraCount_ = 0;
    uint16_t pedals_[3] = {};

    Event &at(uint8_t offset) { return queue_[(head_ + offset) & (capacity - 1)]; }
    static bool isCC(uint8_t status) { return (status & 0xf0) == 0xb0; }
    static bool isPedal(uint8_t key) { return key == 64 || key == 66 || key == 69; }
    static uint8_t pedalIndex(uint8_t key) { return key == 64 ? 0 : key == 66 ? 1 : 2; }
    static bool isRelease(const Event &event) {
        if (isCC(event.status)) return isPedal(event.key) && event.value < 64;
        return event.status < 0x90 || !event.value;
    }
    static uint16_t bit(uint8_t index) { return uint16_t(1u << index); }
    static uint8_t firstBit(uint16_t mask) {
        uint8_t index = 0;
        while (!(mask & 1)) {
            mask >>= 1;
            ++index;
        }
        return index;
    }
    static bool emit(uint8_t *out, uint8_t status, uint8_t key, uint8_t value) {
        out[0] = status;
        out[1] = key;
        out[2] = value;
        return true;
    }
    static uint16_t voice(uint8_t channel, uint8_t key) {
        return (uint16_t(channel) << 7) | key;
    }

    bool noteOn(uint8_t channel, uint8_t key) {
        const uint8_t group = key >> 3;
        const uint8_t mask = bit(key & 7);
        uint8_t &held = held_[channel][group];
        if (held & mask) {
            if (extraCount_ == extraVoices) return false;
            extra_[extraCount_++] = voice(channel, key);
        } else {
            held |= mask;
            groups_[channel] |= bit(group);
            channels_ |= bit(channel);
        }
        return true;
    }

    void noteOff(uint8_t channel, uint8_t key) {
        for (uint8_t i = 0; i < extraCount_; ++i) {
            if (extra_[i] == voice(channel, key)) {
                extra_[i] = extra_[--extraCount_];
                return;
            }
        }
        const uint8_t group = key >> 3;
        uint8_t &held = held_[channel][group];
        held &= ~bit(key & 7);
        if (!held) groups_[channel] &= ~bit(group);
        if (!groups_[channel]) channels_ &= ~bit(channel);
    }

    void release(bool notes) {
        if (notes) releaseNotes_ = channels_ != 0;
        releasePedals_ = (pedals_[0] | pedals_[1] | pedals_[2]) != 0;
    }

    void overflow() {
        warning_ = true;
        reset();
    }

    bool cleanup(uint8_t *out) {
        if (releasePedals_) {
            const uint8_t i = pedals_[0] ? 0 : pedals_[1] ? 1 : 2;
            const uint8_t channel = firstBit(pedals_[i]);
            pedals_[i] &= ~bit(channel);
            release(false);
            return emit(out, 0xb0 | channel, i == 0 ? 64 : i == 1 ? 66 : 69, 0);
        }
        if (extraCount_) {
            const uint16_t id = extra_[--extraCount_];
            return emit(out, 0x80 | (id >> 7), id & 127, 0);
        }
        const uint8_t channel = firstBit(channels_);
        const uint8_t group = firstBit(groups_[channel]);
        const uint8_t key = (group << 3) | firstBit(held_[channel][group]);
        noteOff(channel, key);
        releaseNotes_ = channels_ != 0;
        return emit(out, 0x80 | channel, key, 0);
    }
};

static_assert(sizeof(ThruRoute) <= 650, "Keep both DIN routes in internal SRAM");
