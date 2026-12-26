#pragma once

#include <stdint.h>

// Journal only the six route bits. Each slot is invalidated before reuse and
// committed last so an interrupted edit leaves the preceding slot readable.
class ThruSettings {
    static constexpr uint8_t committed = 0xa7;
    uint8_t saved_ = 0, sequence_ = 255, slot_ = 7;
    uint8_t phase_ = 0, writing_ = 0;

    static bool valid(uint8_t route) {
        return !(route & 0xc0) && (route & 3) != 3; // one sync master at most
    }

public:
    static constexpr uint8_t size = 64;

    template<class Read>
    uint8_t load(Read read) {
        *this = ThruSettings{};
        bool found = false;
        for (uint8_t base = 0; base < size; base += 8) {
            if (read(base) != committed || read(base + 1) != 'M' ||
                read(base + 2) != 'T' || read(base + 3) != 1) continue;
            const uint8_t seq = read(base + 4), route = read(base + 6);
            if (read(base + 5) != uint8_t(~seq) ||
                read(base + 7) != uint8_t(~route) || !valid(route)) continue;
            // At most eight consecutive generations survive, including wrap.
            const uint8_t distance = seq - sequence_;
            if (found && (!distance || distance >= 128)) continue;
            found = true;
            saved_ = route;
            sequence_ = seq;
            slot_ = base / 8;
        }
        return saved_;
    }

    bool pending(uint8_t route) const {
        return phase_ || (route != saved_ && valid(route));
    }

    // Called only when EEPROM is ready. Finish one snapshot before following
    // any edits made during the write. Never wait here for a write to finish.
    template<class Update>
    void service(uint8_t route, Update update) {
        if (!phase_) {
            if (!pending(route)) return;
            writing_ = route;
            slot_ = (slot_ + 1) & 7;
            ++sequence_;
        }
        const uint8_t base = slot_ * 8;
        switch (phase_) {
        case 0: update(base, 0xff); break;
        case 1: update(base + 1, 'M'); break;
        case 2: update(base + 2, 'T'); break;
        case 3: update(base + 3, 1); break;
        case 4: update(base + 4, sequence_); break;
        case 5: update(base + 5, uint8_t(~sequence_)); break;
        case 6: update(base + 6, writing_); break;
        case 7: update(base + 7, uint8_t(~writing_)); break;
        case 8:
            update(base, committed);
            saved_ = writing_;
            phase_ = 0;
            return;
        }
        ++phase_;
    }
};
