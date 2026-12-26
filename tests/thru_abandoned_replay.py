#!/usr/bin/env python3
"""Exercise emergency release with an incomplete host note and an abandoned dump."""
import argparse

from paired_avr_replay import assert_bytes, replay_args, start_bench
from thru_replay import check, push, raw


def protect_valid_dumps(bench):
    # P1 is paused, with no local note owned by the bridge. P2 is still
    # sending, with one owed release. A hold must leave both dumps intact.
    push(bench, 'A')
    push(bench, 'C')
    attack = bytes.fromhex('94 39 54')
    release = bytes.fromhex('84 39 00')
    bench.input_din(1, attack)
    bench.run(12)
    check(bench, din2=attack, usb1=attack)
    prefix = bytes.fromhex('f0 7d 42')
    bench.send_host((1, b'\x04' + prefix), (2, b'\x04' + prefix))
    bench.run(166)
    check(bench, din1=prefix, din2=prefix)
    bench.main.buttons = 0xfe
    data = bytes.fromhex('01 02 03')
    for _ in range(11):
        bench.send_host((2, b'\x04' + data))
        bench.run(96)
    bench.main.buttons = 0xff
    bench.run(32)
    check(bench, din2=data * 11)
    end = bytes.fromhex('07 20 21 f7')
    bench.send_host((1, end), (2, end))
    bench.run(14)
    check(bench, din1=end[1:], din2=end[1:] + release)
    print('Clear preserved both the paused unowned dump and the live slow dump. Release followed EOX.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    replay_args(parser)
    parser.add_argument('--characterize-rc1', action='store_true',
                        help='assert the original RC1 missing-EOX limitation and verify recovery')
    parser.add_argument('--protect-dumps', action='store_true',
                        help='check an unrelated paused dump and an active slow dump during clear')
    args = parser.parse_args()
    bench, _ = start_bench(parser, args)
    if args.protect_dumps:
        return protect_valid_dumps(bench)
    for keys in ('A', 'CD', 'A', 'CD'):
        push(bench, keys)
    one = bytes.fromhex('94 39 54 b4 40 7f')
    two = bytes.fromhex('98 36 50 b8 42 7f')
    ends = (bytes.fromhex('b8 42 00 88 36 00'), bytes.fromhex('b4 40 00 84 39 00'))
    bench.input_din(1, one)
    bench.input_din(2, two)
    bench.run(14)
    check(bench, din1=two, din2=one, usb1=one, usb2=two)
    # Two incomplete host messages. The USB connection stays up throughout.
    partial, opened = bytes.fromhex('91 23'), bytes.fromhex('f0 7d 01')
    bench.send_host((1, raw(partial)), (2, b'\x04' + opened))
    bench.run(175)
    check(bench, din1=partial, din2=opened)
    # The player tries to release both notes while the host has stopped.
    bench.input_din(1, bytes.fromhex('84 39 00'))
    bench.input_din(2, bytes.fromhex('88 36 00'))
    bench.run(45)
    assert not bench.output_din(1) and not bench.output_din(2)
    bench.main.buttons = 0xfe
    bench.run(1045)
    bench.main.buttons = 0xff
    bench.run(36)
    assert_bytes(bench.output_din(1), ends[0], 'cleanup after truncated host note')
    expected = b'\xf7' + ends[1]
    before = bench.output_din(2)
    print(f'After 1045 ms A hold: P1 {bench.output_din(1).hex()}, P2 {before.hex() or "silent"}', flush=True)
    # Late EOX must finish the earlier transfer at most once. Never play
    # stale held keys if a new channel event arrives a moment later.
    bench.send_host((2, bytes.fromhex('05 f7 00 00')))
    bench.run(12)
    assert_bytes(bench.output_din(2), expected, 'exactly one EOX and one cleanup')
    bench.clear()
    bench.input_din(1, one)
    bench.input_din(2, two)
    bench.send_host((1, bytes.fromhex('09 90 31 40')), (2, bytes.fromhex('09 90 3e 47')))
    bench.run(12)
    check(bench, din1=bytes.fromhex('90 31 40'), din2=bytes.fromhex('90 3e 47'), usb1=one, usb2=two)
    print('Late EOX and fresh host traffic passed. Both local routes are off.', flush=True)
    if args.characterize_rc1:
        assert before == b'', 'RC1 behavior changed, retry without --characterize-rc1'
        print('RC1 limitation reproduced: a missing EOX delayed pedal and note release past the emergency hold.')
    else:
        assert_bytes(before, expected, 'emergency release must not depend on a future EOX')


if __name__ == '__main__':
    main()
