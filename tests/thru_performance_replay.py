#!/usr/bin/env python3
"""Stress Thru with mixed-rate two-way performance traffic and simultaneous USB."""
import argparse
from math import ceil
from statistics import median

from paired_avr_replay import CYCLES_PER_MS, assert_bytes, byte_cycles, replay_args, start_bench
from panel_replay import capture_oled, pixels
from thru_replay import check, push, raw


def play(bench, leader, screen, interval, allow_overload, groups):
    # In musical mode each tick starts a group of blocks. Twelve ticks
    # at 120 BPM span 250 ms. Other runs use two dense ticks per block.
    blocks = 12 * groups if groups else 192 // interval
    step = (250 * CYCLES_PER_MS / blocks) if groups else interval * CYCLES_PER_MS
    bench.clear()
    assert (bench.divisor(1), bench.divisor(2)) == (7, 3)
    bench.usb.pause_in_until = bench.usb.cycles + 120 * CYCLES_PER_MS
    start = bench.main.cycles + 2 * CYCLES_PER_MS
    guest, host, usb, times = {}, {}, {}, {}
    for port in (1, 2):
        # The extra sync on the other DIN is intentional. Only one direction
        # may cross locally. Both original streams still belong to the host.
        stream = bench.main.inputs[port]
        assert not stream
        expected, expanded = bytearray(), bytearray()
        times[port] = []
        spacing = byte_cycles(bench.divisor(port))
        for n in range(blocks):
            channel = (n * 5 + port) % 14
            key = (n * 37 + port * 11) % 116
            cat = 0x90 | channel
            cc = 0xb0 | channel
            a = bytes((cat, key, n+1))
            b = bytes((cat, key+12, 127-n))
            c = bytes((cc, 1, n))
            d = bytes((cc, 7, 127-n))
            e = bytes((0x80 | channel, key, 32))
            f = bytes((cat, key+12, 0))
            tick_a = b'\xf8' if not groups or n % groups == 0 else b''
            tick_d = b'' if groups else b'\xf8'
            raw_block = (a[:2] + tick_a + a[2:] + b[1:] + c + d[1:2] +
                         tick_d + d[2:] + e + f)
            visible = tick_a + a + b + c + tick_d + d + e + f
            if n == 0:
                raw_block, visible = b'\xfa' + raw_block, b'\xfa' + visible
            if n == blocks - 1:
                raw_block, visible = raw_block + b'\xfc', visible + b'\xfc'
            expected.extend(a + b + c + d + e + f)
            expanded.extend(visible)
            assert len(raw_block) * spacing < step
            for i, byte in enumerate(raw_block):
                at = start + round(n * step) + (i + 1 - int(bool(groups and not n))) * spacing
                stream.append((at, byte, 0))
                if byte >= 0xf8:
                    times[port].append((at, byte))
        guest[port], usb[port] = bytes(expected), bytes(expanded)
        host[port] = [bytes((0xbe + port - 1, 10, i)) for i in range(64)]
    bench.send_host(*((p, (raw(b'\xfa\xf8\xfb\xfc') if p != leader else b'') +
                       b''.join(b'\x0b' + e for e in host[p])) for p in (1, 2)))
    bench.run(round(blocks * step / CYCLES_PER_MS) + 95)
    warning = pixels("THRU ERR") in screen[3]
    mode = f"120 BPM, {groups * 288} events/s" if groups else f"Interval {interval} ms"
    print(f"{mode}, {blocks*6} local messages per direction, THRU ERR {warning}", flush=True)
    bench.assert_no_loss()
    bench.check_usb_banks()
    assert (bench.divisor(1), bench.divisor(2)) == (7, 3)
    exact = True
    for port in (1, 2):
        assert_bytes(bench.read_host(port), usb[port], f'USB IN {port}')
        wire = bench.output_din(port, remove_sense=True)
        voice = bytes(x for x in wire if x < 0xf8)
        assert len(voice) % 3 == 0
        packets = [voice[i:i+3] for i in range(0, len(voice), 3)]
        host_status = host[port][0][0]
        assert [p for p in packets if p[0] == host_status] == host[port], 'host CCs'
        local = b''.join(p for p in packets if p[0] != host_status)
        if local != guest[3-port]:
            exact = False
            print(f'P{port}: {len(local)//3}/{blocks*6} local messages including cleanup', flush=True)
            if not allow_overload:
                assert_bytes(local, guest[3-port], f'local output on P{port}')
            remaining = {}
            candidates = [guest[3-port][i:i+3] for i in range(0, len(guest[3-port]), 3)]
            for i in range(0, len(local), 3):
                e = local[i:i+3]
                key = (e[0] & 15, e[1])
                if e[0] >> 4 == 8 and e[2] == 0:
                    assert remaining.get(key, 0), 'unmatched cleanup'
                else:
                    assert e in candidates, f'unexpected local data {e.hex()}'
                    candidates = candidates[candidates.index(e)+1:]
                if e[0] >> 4 == 9 and e[2]:
                    remaining[key] = remaining.get(key, 0) + 1
                elif e[0] >> 4 in (8, 9) and remaining.get(key, 0):
                    remaining[key] -= 1
            assert not any(remaining.values()), 'a routed key remained down'
            assert warning, 'lost local messages without THRU ERR'
        sync = [(at, b) for at, b in bench.main.outputs[port] if b >= 0xf8 and b != 0xfe]
        if port == leader:
            assert not sync, 'sync returned to leader'
            continue
        assert_bytes(bytes(b for _, b in sync), bytes(b for _, b in times[leader]), 'sync sequence')
        delays = sorted((end - begin) / 16 for (begin, _), (end, _) in zip(times[leader], sync))
        assert len(delays) == (14 if groups else 2 * blocks + 2)
        assert delays[0] > 0 and delays[-1] < 500, delays
        print(f'P{leader} to P{port}, {len(delays)} sync messages, '
              f'median {median(delays):.2f} us, p99 {delays[ceil(.99 * len(delays))-1]:.2f} us, '
              f'max {delays[-1]:.2f} us', flush=True)
    assert not warning or allow_overload, 'unexpected warning'
    print('Exact local data.' if exact else 'Overload detected, all forwarded attacks released.',
          'All 128 host CCs, both USB copies and rates intact.', flush=True)
    bench.clear()
    a = bytes.fromhex('93 20 40 b3 01 10 83 20 00')
    b = bytes.fromhex('96 21 55 b6 08 21 86 21 00')
    bench.input_din(1, a)
    bench.input_din(2, b)
    bench.run(10)
    check(bench, din1=b, din2=a, usb1=a, usb2=b)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    replay_args(parser)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--groups-at-120-bpm', type=int, choices=range(1, 11),
                      help='number of six-message blocks per 120 BPM clock tick')
    mode.add_argument('--interval', type=int, choices=(2, 3, 4, 6, 8, 12, 16, 24), default=8,
                        help='milliseconds per group of six local messages and two ticks per port')
    parser.add_argument('--characterize-overload', action='store_true',
                        help='permit warned local load shedding, require exact host, sync and cleanup')
    args = parser.parse_args()
    bench, _ = start_bench(parser, args)
    screen = capture_oled(bench.main)
    bench.negotiate(4, (1,))
    bench.negotiate(7, (2,))
    bench.run(25)
    for keys in ('A', 'BCD', 'A', 'CD'):
        push(bench, keys)
    play(bench, 1, screen, args.interval, args.characterize_overload, args.groups_at_120_bpm)
    push(bench, 'B')
    play(bench, 2, screen, args.interval, args.characterize_overload, args.groups_at_120_bpm)
    # Turning off the note and CC switches should have no leftover releases.
    bench.clear()
    for keys in ('CD', 'A', 'CD'):
        push(bench, keys)
    for port in (1, 2):
        assert not bench.output_din(port, remove_sense=True), 'unmatched note on shutdown'
    bench.assert_no_loss()
    print('Clean shutdown. Lowest ATmega2560 SP', hex(bench.main.lowest_stack))


if __name__ == '__main__':
    main()
