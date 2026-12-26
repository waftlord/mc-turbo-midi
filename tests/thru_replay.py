#!/usr/bin/env python3
"""Replay encoder pushes and local DIN routing on the compiled 2560 + 16U2 pair."""

import argparse
from copy import deepcopy

from paired_avr_replay import CYCLES_PER_MS, assert_bytes, replay_args, start_bench


def push(bench, keys, down_ms=24):
    """Press active-low switches on the modeled shift register, including debounce."""
    bench.main.buttons = 0xff
    for key in keys:
        bench.main.buttons &= ~(1 << 'ABCD'.index(key))
    bench.run(down_ms)
    bench.main.buttons = 0xff
    bench.run(24)


def raw(data):
    return b''.join(bytes((15, byte, 0, 0)) for byte in data)


def check(bench, *, din1=b'', din2=b'', usb1=b'', usb2=b''):
    for port, din, usb in ((1, din1, usb1), (2, din2, usb2)):
        assert_bytes(bench.output_din(port, remove_sense=bench.divisor(port) != 31), din,
                     f'P{port} DIN OUT')
        assert_bytes(bench.read_host(port), usb, f'P{port} USB IN')
    bench.check_usb_banks()
    bench.assert_no_loss()
    bench.clear()


def sync(bench):
    # Stray encoder taps on the speed screen must leave both routes off.
    push(bench, 'BCD')
    leader = bytes.fromhex('fa f8 94 3c 40 b4 01 33 84 3c 00 fc')
    follower = bytes.fromhex('fb f8 90 24 50 b0 08 62 80 24 00 fc')
    bench.input_din(1, leader)
    bench.input_din(2, follower)
    bench.run(12)
    check(bench, usb1=leader, usb2=follower)

    push(bench, 'A')
    push(bench, 'B')
    check(bench)  # Enabling does not manufacture transport events.
    clock = bytes.fromhex('fa f8 fb f8 fc')
    # Feed the same clock from USB, plus unrelated channel data. Only the
    # follower's duplicate clock is suppressed. Both USB inputs remain live.
    host_note = bytes.fromhex('91 42 7f')
    bench.send_host((1, raw(clock)), (2, raw(clock + host_note)))
    bench.run(10)
    check(bench, din1=clock, din2=host_note)
    source = bytes.fromhex('f2 01 02 fa f8 fe fb f8 ff fc')
    bench.input_din(1, source)
    bench.input_din(2, follower)
    bench.run(14)
    check(bench, din2=clock, usb1=source, usb2=follower)

    # A clock in a source SysEx must interrupt the destination's unrelated
    # host dump, even with many bytes already waiting for the transmitter.
    dump = b'\xf0\x7d' + bytes(range(128)) + b'\xf7'
    bench.send_host((2, bench.packetize(dump)))
    bench.run(14)
    assert 0 < len(bench.output_din(2)) < len(dump), 'expected active P2 dump'
    stream = bytes.fromhex('f0 7d 04 fa 00 01 02 f8 03 04 05 fb 06 07 08 f8 fc f7')
    bench.input_din(1, stream)
    bench.run(50)
    wire = bench.output_din(2)
    assert wire[:1] == b'\xf0' and wire[-1:] == b'\xf7', 'sync missed the open SysEx'
    assert_bytes(bytes(b for b in wire if b < 0xf8), dump, 'P2 host dump integrity')
    assert_bytes(bytes(b for b in wire if b >= 0xf8), clock, 'P2 sync order')
    check(bench, din2=wire, usb1=stream)

    push(bench, 'A')
    push(bench, 'B')
    bench.input_din(1, leader)
    bench.input_din(2, follower)
    bench.run(14)
    check(bench, din1=b'\xfb\xf8\xfc', usb1=leader, usb2=follower)
    push(bench, 'B')
    bench.input_din(2, clock)
    bench.send_host((1, raw(clock)))
    bench.run(10)
    check(bench, din1=clock, usb2=clock)


def notes(bench):
    push(bench, 'A')
    push(bench, 'C')
    # Clock between running-status note messages, release by velocity zero,
    # explicit note off, then orphan data after system common and SysEx.
    source = bytes.fromhex('94 3c 70 f8 3d 31 3c 00 84 3d 11 f2 00 00 44 55 '
                           'b4 08 67 f0 7d 01 f7 08 68')
    expanded = bytes.fromhex('94 3c 70 f8 94 3d 31 94 3c 00 84 3d 11 f2 00 00 '
                             'b4 08 67 f0 7d 01 f7')
    bench.input_din(1, source)
    bench.run(18)
    check(bench, din2=bytes.fromhex('94 3c 70 94 3d 31 94 3c 00 84 3d 11'), usb1=expanded)

    push(bench, 'D')
    source = bytes.fromhex('b4 77 7f 78 00 7b 00 7f 00 c4 10 d4 11 a4 3c 30 e4 00 40')
    expanded = bytes.fromhex('b4 77 7f b4 78 00 b4 7b 00 b4 7f 00 c4 10 d4 11 a4 3c 30 e4 00 40')
    bench.input_din(1, source)
    bench.run(16)
    check(bench, din2=bytes.fromhex('b4 77 7f'), usb1=expanded)

    # Raw CIN F host data after the CC still belongs to the host's Note On.
    bench.send_host((2, raw(bytes.fromhex('90 3c 40'))))
    bench.run(8)
    cc = bytes.fromhex('b0 08 50')
    bench.input_din(1, cc)
    bench.run(8)
    bench.send_host((2, raw(bytes.fromhex('3d 41'))))
    bench.run(8)
    check(bench, din2=bytes.fromhex('90 3c 40 b0 08 50 90 3d 41'), usb1=cc)

    # A local channel message must wait for a partial host note to finish.
    bench.send_host((2, raw(bytes.fromhex('93 55'))))
    bench.run(6)
    bench.input_din(1, cc)
    bench.run(6)
    bench.send_host((2, raw(b'\x40')))
    bench.run(8)
    check(bench, din2=bytes.fromhex('93 55 40') + cc, usb1=cc)

    push(bench, 'A')
    push(bench, 'D')
    forward = bytes.fromhex('94 3f 32 b4 07 44')
    reverse = bytes.fromhex('90 24 36 b0 08 66')
    bench.input_din(1, forward)
    bench.input_din(2, reverse)
    bench.run(12)
    check(bench, din1=reverse[3:], din2=forward, usb1=forward, usb2=reverse)
    push(bench, 'C')
    bench.input_din(2, reverse)
    bench.run(10)
    check(bench, din1=reverse, usb2=reverse)
    push(bench, 'C')
    check(bench, din1=bytes.fromhex('80 24 00'))
    push(bench, 'A')
    push(bench, 'C')
    check(bench, din2=bytes.fromhex('84 3f 00'))


def panic(bench):
    push(bench, 'A')
    push(bench, 'BCD')
    push(bench, 'A')
    push(bench, 'CD')
    one = bytes.fromhex('94 3f 32 b4 40 7f')
    two = bytes.fromhex('90 24 36 90 24 36 b0 08 66')
    bench.input_din(1, one)
    bench.input_din(2, two)
    bench.run(12)
    check(bench, din1=two, din2=one, usb1=one, usb2=two)
    bench.main.buttons = 0xfe
    bench.run(960)
    bench.input_din(1, b'\xf8')
    bench.run(10)
    check(bench, din2=b'\xf8', usb1=b'\xf8')
    bench.run(75)
    # Two attacks need two releases, and the forwarded sustain must also end.
    check(bench, din1=bytes.fromhex('80 24 00 80 24 00'), din2=bytes.fromhex('b4 40 00 84 3f 00'))
    bench.main.buttons = 0xff
    bench.run(24)
    push(bench, 'BCD')  # Must be ignored, so the hold cannot have reopened setup.
    bench.input_din(1, b'\xfa' + one)
    bench.input_din(2, b'\xfb' + two)
    bench.run(12)
    check(bench, usb1=b'\xfa' + one, usb2=b'\xfb' + two)


def mixed(bench):
    push(bench, 'A')
    push(bench, 'A')
    push(bench, 'BCD')
    bench.negotiate(4, (1,))
    bench.negotiate(7, (2,))
    assert (bench.divisor(1), bench.divisor(2)) == (7, 3)
    # A stalled USB IN reader must not hold up local 8x -> 4x routing.
    bench.usb.pause_in_until = bench.usb.cycles + 35 * CYCLES_PER_MS
    stream = bytes.fromhex('fa 90 24 50 b0 08 62 80 24 00')
    bench.input_din(2, stream)
    bench.run(6)
    bench.input_din(2, b'\xf8')
    tick_at = bench.main.inputs[2][-1][0]
    bench.run(3)
    end, byte = bench.main.outputs[1][-1]
    assert byte == 0xf8 and end > tick_at, 'P1 clock missing while USB IN paused'
    delay_us = (end - tick_at) / 16
    assert delay_us < 500, f'mixed-rate clock took {delay_us:g} us'
    bench.input_din(2, b'\xfc')
    bench.input_din(1, b'\xf8')
    bench.run(8)
    expected = stream + b'\xf8\xfc'
    assert_bytes(bench.output_din(1, remove_sense=True), expected, 'local thru during USB stall')
    assert not bench.read_host(1) and not bench.read_host(2)
    bench.run(30)
    check(bench, din1=expected, usb1=b'\xf8', usb2=expected)
    assert (bench.divisor(1), bench.divisor(2)) == (7, 3)
    print(f'8x to 4x clock, input completion to output completion: {delay_us:g} us', flush=True)


def pressure(bench):
    push(bench, 'A')
    push(bench, 'BCD')
    bench.negotiate(7, (1,))
    # Each Tune Request needs an entire 4-byte USB event. This exceeds the
    # 8 KiB event queue plus pending IN banks, well inside the raw DIN ring.
    # Local forwarding must still see fresh bytes from the 8x source.
    backlog = b'\xf6' * 2304
    bench.usb.pause_in_until = bench.usb.cycles + 130 * CYCLES_PER_MS
    bench.input_din(1, backlog)
    bench.run(108)
    assert not bench.main.inputs[1] and not bench.read_host(1)
    phrase = bytes.fromhex('fa 94 36 60 b4 02 33 84 36 00')
    bench.input_din(1, phrase)
    bench.run(8)
    bench.input_din(1, b'\xf8\xfc')
    bench.run(8)
    expected = phrase + b'\xf8\xfc'
    assert_bytes(bench.output_din(2), expected, 'live 8x to 1x while USB blocked')
    assert not bench.read_host(1)
    # Once the reader resumes, queued input must not cause a second pass.
    expected_length = 4 * (len(backlog) + 6)
    bench.run(255, lambda: len(bench.usb.in_wire) >= expected_length)
    bench.run(10)
    check(bench, din2=expected, usb1=backlog + expected)
    assert (bench.divisor(1), bench.divisor(2)) == (3, 31)


def main():
    cases = {test.__name__: test for test in (sync, notes, mixed, pressure, panic)}
    parser = argparse.ArgumentParser(description=__doc__)
    replay_args(parser)
    parser.add_argument('--case', choices=(*cases, 'all'), default='all')
    args = parser.parse_args()
    bench, _ = start_bench(parser, args)
    bench.run(210)  # Bench already ran 95 ms. Let the boot splash finish.
    check(bench)
    for name, test in cases.items():
        if args.case in (name, 'all'):
            print(f'Running {name} ...', flush=True)
            test(deepcopy(bench) if args.case == 'all' else bench)
            print(f'{name} passed', flush=True)


if __name__ == '__main__':
    main()
