#!/usr/bin/env python3
"""Exercise release safety when live thru loses MIDI data or a destination."""
import argparse

from negotiation_fault_replay import request
from paired_avr_replay import assert_bytes, command, replay_args, speed_report, start_bench
from thru_replay import check, push


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    replay_args(parser)
    bench, _ = start_bench(parser, parser.parse_args())
    bench.run(210)
    push(bench, 'A')
    push(bench, 'BCD')
    note = bytes.fromhex('94 3c 45')
    off = bytes.fromhex('84 3c 00')
    bench.input_din(1, note)
    bench.run(10)
    check(bench, din2=note, usb1=note)

    # Losing a wire byte cancels running status and releases a held key.
    # A corrupt realtime byte must never become a local clock.
    bench.input_din(1, b'\xf8', fault=0x10)
    bench.run(10)
    check(bench, din2=off)
    bench.input_din(1, b'\x3d\x44' + note)
    bench.run(10)
    check(bench, din2=note, usb1=note)
    print('DIN framing error released the held note, canceled running status and suppressed bad clock')

    # A long host SysEx cannot contain either a local attack or a release.
    # The stale attack expires. An owed Note Off must follow the actual EOX.
    dump = b'\xf0\x7d' + bytes(range(128)) * 2 + b'\xf7'
    bench.send_host((2, bench.packetize(dump)))
    bench.run(12)
    assert 0 < len(bench.output_din(2)) < len(dump)
    blocked = bytes.fromhex('94 40 4b f8 84 3c 00 fc')
    bench.input_din(1, blocked)
    bench.run(100)
    wire = bench.output_din(2)
    assert wire.index(0xf8) < wire.index(0xfc) < wire.index(0xf7)
    assert_bytes(bytes(b for b in wire if b < 0xf8), dump + off, 'release after long dump')
    check(bench, din2=wire, usb1=blocked)
    print('Long SysEx passed sync, expired stale Note On, kept pending release and exact payload')

    # Turn off the final route while a speed probe is still awaiting a reply.
    # Recovery should complete the owed release without rearming the route.
    bench.input_din(1, note)
    bench.run(8)
    check(bench, din2=note, usb1=note)
    request(bench, 2, 4)
    bench.run(9)
    check(bench, din2=command(0x10))
    bench.input_din(1, b'\xfa\xf8' + note)
    bench.main.buttons = 0xf1  # B + C + D down
    bench.run(24)
    check(bench, usb1=b'\xfa\xf8' + note)
    bench.main.buttons = 0xff
    bench.run(45)
    check(bench, din2=off, usb2=speed_report(1))
    bench.input_din(1, b'\xf8' + note)
    bench.run(8)
    check(bench, usb1=b'\xf8' + note)
    print('Muted during Turbo probe, released after timeout with all routes off, no stale replay')
    print(f'Lowest modeled main stack pointer 0x{bench.main.lowest_stack:04x}')


if __name__ == '__main__':
    main()
