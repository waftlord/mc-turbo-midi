#!/usr/bin/env python3
"""Stress the merged DIN outputs and measure the compiled pair's sync path."""
import argparse
from copy import deepcopy
from statistics import median

from paired_avr_replay import CYCLES_PER_MS, assert_bytes, replay_args, start_bench
from thru_replay import check, push


def merge(bench):
    # Keep both ordinary UART queues full. Each local message must break in
    # before the USB backlog drains, without splitting a host CC into pieces.
    host = {p: [bytes((0xb0 + p, 7, i)) for i in range(120)] for p in (1, 2)}
    bench.send_host(*((p, b''.join(b'\x0b' + cc for cc in host[p])) for p in (1, 2)))
    bench.run(18)
    local = {1: bytes.fromhex('94 3c 45 b4 01 33 84 3c 00'),
             2: bytes.fromhex('98 22 60 b8 08 50 88 22 00')}
    for p in (1, 2):
        assert 10 < len(bench.output_din(p)) < 360
        bench.input_din(p, local[p])
    bench.run(25)
    for p in (1, 2):
        assert local[3-p][-3:] in bench.output_din(p), 'local release starved under continuous USB'
        assert len(bench.output_din(p)) < 360
    bench.run(105)
    for p in (1, 2):
        wire = bench.output_din(p)
        events = [wire[i:i+3] for i in range(0, len(wire), 3)]
        assert [ev for ev in events if ev[0] == 0xb0 + p] == host[p]
        guests = b''.join(ev for ev in events if ev[0] != 0xb0 + p)
        assert_bytes(guests, local[3-p], f'P{p} merged guests')
        assert_bytes(bench.read_host(p), local[p], f'P{p} input copy')
    bench.assert_no_loss()
    bench.check_usb_banks()
    print('Continuous host stream, 120 CCs on each output, both local phrases released within 25 ms')


def loaded_sync(bench, records, dual=False):
    leader, follower = (2, 1) if dual else (1, 2)
    if dual:
        push(bench, 'B')  # second row is selected, move sync to P2
        bench.negotiate(7)
    else:
        bench.negotiate(4, (1,))
        bench.negotiate(7, (2,))
    # Interleave transport and clocks at USB packet boundaries in the MD
    # records. Simultaneously send different checksummed dumps the other way.
    source = bytearray(b'\xfa')
    for record in records:
        for i in range(0, len(record), 129):
            if i:
                source.append(0xf8)
            source.extend(record[i:i+129])
    source.append(0xfc)
    other = b''.join(reversed(records))
    bench.usb.pause_in_until = bench.usb.cycles + 100 * CYCLES_PER_MS
    bench.input_din(leader, source)
    bench.input_din(follower, other)
    sync_in = [(when, byte) for when, byte, _ in bench.main.inputs[leader] if byte >= 0xf8]
    for p in (1, 2):
        pending = bench.main.inputs[p]
        last = pending[-1][0]
        pending.extend((last + delay * CYCLES_PER_MS, 0xfe, 0) for delay in range(150, 1200, 150))
    host = {leader: records[::-1], follower: records + records}
    bench.send_host(*((p, b''.join(bench.packetize(record) for record in host[p])) for p in (1, 2)))
    bench.run(950, lambda: all(len(bench.main.outputs[p]) >= sum(map(len, host[p])) for p in (1, 2))
              and len(bench.usb.in_wire) >= 4 * (sum((len(r)+2)//3 for r in records) * 2 + len(sync_in)))
    bench.run(18)
    assert (bench.divisor(1), bench.divisor(2)) == ((3, 3) if dual else (7, 3))
    assert_bytes(bench.read_host(leader), bytes(source), 'source plus sync at USB IN')
    assert_bytes(bench.read_host(follower), other, 'other USB IN')
    for p in (1, 2):
        wire = bytes(b for _, b in bench.main.outputs[p] if b < 0xf8)
        assert_bytes(wire, b''.join(host[p]), f'P{p} DIN dump payload')
    assert not any(b >= 0xf8 and b != 0xfe for _, b in bench.main.outputs[leader])
    sync_out = [(at, b) for at, b in bench.main.outputs[follower] if b >= 0xf8 and b != 0xfe]
    assert [b for _, b in sync_out] == [b for _, b in sync_in]
    delays = [(end - start) / 16 for (start, _), (end, _) in zip(sync_in, sync_out)]
    assert min(delays) > 0 and max(delays) < 500, delays
    bench.assert_no_loss()
    bench.check_usb_banks()
    print(f'P{leader} {8 if dual else 4}x to P{follower} 8x under four simultaneous dump streams and 100 ms USB IN pause, '
          f'{len(delays)} sync bytes, completion-to-completion median {median(delays):g} us, '
          f'max {max(delays):g} us')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    replay_args(parser)
    parser.add_argument('--case', choices=('merge', 'loaded', 'dual'))
    args = parser.parse_args()
    bench, records = start_bench(parser, args)
    bench.run(210)
    for keys in ('A', 'BCD', 'A', 'CD'):
        push(bench, keys)
    check(bench)
    if args.case in (None, 'merge'):
        merge(deepcopy(bench))
    if args.case in (None, 'loaded'):
        loaded_sync(deepcopy(bench), records)
    if args.case in (None, 'dual'):
        loaded_sync(bench, records, dual=True)


if __name__ == '__main__':
    main()
