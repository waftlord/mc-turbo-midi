#!/usr/bin/env python3
"""Verify idle/reset recovery on the paired v1.0.4 candidate HEX images."""
import argparse

from paired_avr_replay import CYCLES_PER_MS, STATUS, assert_bytes, replay_args, speed_report, start_bench
from panel_replay import capture_oled, check_port


def diagnostics(bench, port, rate, fallback):
    bench.clear()
    request = bytes.fromhex('f0 7d 4d 43 4c 01 04 f7')
    bench.send_host((port, bench.packetize(request)))
    bench.run(12)
    reply = bench.read_host(port)
    prefix = bytes.fromhex('f0 7d 4d 43 4c 01 05 01 00 04 01') + bytes((rate, fallback))
    assert len(reply) == 18 and reply.startswith(prefix) and reply[-1] == 0xf7, reply.hex()
    assert not bench.read_host(3 - port) and not bench.output_din(port, remove_sense=True)
    bench.clear()
    return tuple(reply[-5:-1])


def verify_music(bench):
    bench.clear()
    for port in (1, 2):
        incoming = bytes((0x90, 36 + port, 100))
        outgoing = bytes((0x91, 60 + port, 80))
        bench.input_din(port, incoming)
        bench.send_host((port, bytes((9,)) + outgoing))
    bench.run(14)
    for port in (1, 2):
        assert_bytes(bench.read_host(port), bytes((0x90, 36 + port, 100)), 'incoming note')
        assert_bytes(bench.output_din(port, remove_sense=True), bytes((0x91, 60 + port, 80)), 'outgoing note')
    bench.assert_no_loss()
    bench.clear()


def normal_idle_and_fault(bench):
    screen = capture_oled(bench.main)
    bench.run(360)
    for port in (0, 1):
        check_port(screen, port, '1X', 'READY')
    # Pure framing noise before the first non-realtime status is suppressed.
    bench.input_din(1, b'\x00', fault=0x10)
    bench.run(10)
    check_port(screen, 0, '1X', 'READY')
    verify_music(bench)
    bench.input_din(1, b'\x00', fault=0x10)
    bench.run(12)
    assert not bench.read_host(1), 'ordinary framing loss injected a speed report'
    check_port(screen, 0, '1X', '', 'DIN ERR')
    bench.clear()
    # A receiver that has lost the status cannot safely expand orphan data.
    bench.input_din(1, bytes.fromhex('3d 41 f8 3e 42 fa fc ff'))
    bench.run(12)
    assert_bytes(bench.read_host(1), bytes.fromhex('f8 fa fc ff'), 'orphan continuations and realtime')
    verify_music(bench)
    bench.run(410)
    bench.status(1)
    check_port(screen, 0, '1X', 'READY')
    check_port(screen, 1, '1X', 'READY')
    assert diagnostics(bench, 1, 1, 0) == (1, 0, 0, 0)
    assert diagnostics(bench, 2, 1, 0) == (0, 0, 0, 0)
    print('1x idle clean; fresh notes clear DIN ERR; read-only replies and both routes exact.', flush=True)

    # Truncation without a UART flag: partial dump holds a read-only report.
    prefix = bytes.fromhex('f0 7d 01 02 03 04')
    bench.input_din(2, prefix)
    bench.run(12)
    assert_bytes(bench.read_host(2), prefix, 'open dump')
    bench.clear()
    bench.send_host((2, bench.packetize(STATUS)))
    bench.run(800)
    assert not bench.read_host(2)
    bench.input_din(2, bytes.fromhex('90 40 44'))
    bench.run(15)
    assert_bytes(bench.read_host(2), bytes.fromhex('f7 90 40 44') + speed_report(1), 'reply at next boundary')
    print('Open DIN SysEx held a read-only query for 800 ms. Next note closed it and released the reply.',
          flush=True)


def quiet_warning_expiry(bench):
    screen = capture_oled(bench.main)
    bench.run(200)
    verify_music(bench)
    bench.input_din(1, b'\x00', fault=0x10)
    bench.run(1100)
    bench.input_din(1, b'\x00', fault=0x10)
    bench.run(1000)
    check_port(screen, 0, '1X', '', 'DIN ERR')
    bench.run(1050)
    check_port(screen, 0, '1X', 'READY')
    assert not bench.read_host(1)
    assert diagnostics(bench, 1, 1, 0) == (2, 0, 0, 0)
    print('Repeated framing fault extended the warning; two quiet seconds restored READY and kept counters.',
          flush=True)


def sample_single_sense(receiver_multiple):
    # One isolated 1x FE has precisely one falling edge (the start edge).
    # Ideal, aligned 8N1 receiver sampling at its own bit centers.
    bits = [0] + [(0xfe >> bit) & 1 for bit in range(8)] + [1]
    samples = [bits[(2 * bit + 1) // (2 * receiver_multiple)] for bit in range(10)]
    value = sum(samples[i + 1] << i for i in range(8))
    return value, 0 if samples[9] else 0x10


def wrong_baud(bench):
    assert sample_single_sense(1) == (0xfe, 0)
    assert sample_single_sense(2) == (0xf8, 0)
    assert sample_single_sense(4) == (0x80, 0)
    assert sample_single_sense(8) == (0, 0x10)
    bench.negotiate(2, (1,))
    bench.negotiate(4, (2,))
    bench.clear()
    expected = {1: bytearray(), 2: bytearray()}
    bench.run(20)
    for i in range(8):
        for port in (1, 2):
            multiple = 32 // (bench.divisor(port) + 1)
            value, flags = sample_single_sense(multiple)
            end = bench.main.cycles + 19 * 256 // multiple
            bench.main.inputs[port].append((end, value, flags))
            if value >= 0xf8:
                expected[port].append(value)
        bench.run(150)
        if i >= 1:
            assert (bench.divisor(1), bench.divisor(2)) == (31, 31)
    for port in (1, 2):
        got = bench.read_host(port)
        assert got.count(speed_report(1)) == 1
        assert_bytes(got.replace(speed_report(1), b''), expected[port], 'correct post-reset observations')
    assert 0 < expected[1].count(0xf8) <= 2
    bench.status(1)
    verify_music(bench)
    assert diagnostics(bench, 1, 1, 1) == (0, 0, 0, 0)
    print('Continuous wrong-baud sense: P1 and P2 returned to 1x within 320 ms; subsequent FE and notes exact.',
          flush=True)


def partial_message_at_reset(bench):
    bench.negotiate(4)
    # P1 lost power mid-Note On. P2 lost power during an already-visible SysEx.
    bench.input_din(1, bytes.fromhex('90 3c'))
    bench.input_din(2, bytes.fromhex('f0 7d 31 32'))
    bench.run(20)
    assert not bench.read_host(1)
    assert_bytes(bench.read_host(2), bytes.fromhex('f0 7d 31'), 'partial group before loss')
    bench.clear()
    bench.run(345)
    assert (bench.divisor(1), bench.divisor(2)) == (31, 31)
    assert_bytes(bench.read_host(1), speed_report(1), 'P1 fallback')
    assert_bytes(bench.read_host(2), bytes.fromhex('32 f7') + speed_report(1), 'P2 recovery boundary')
    bench.clear()
    # No new channel status since the rate fell back. Check for cross-session data.
    for port in (1, 2):
        bench.input_din(port, bytes.fromhex('45 3d 46'))
    bench.run(15)
    assert not bench.read_host(1) and not bench.read_host(2), 'orphan resumed an old message'
    verify_music(bench)
    print('Silent fallback closed open SysEx, discarded partial note/running status, and kept fresh notes.',
          flush=True)


def reset_from_8x(bench):
    bench.negotiate(7, (1,))
    bench.negotiate(4, (2,))
    # At 8x the first received character of a slow FE has a bad stop bit.
    value, flags = sample_single_sense(8)
    assert flags == 0x10
    bench.input_din(1, bytes((value,)), flags)
    for i in range(4):
        bench.input_din(2, bytes((0xfe, 0x90, 52 + i, 64)))
        bench.run(100)
    assert (bench.divisor(1), bench.divisor(2)) == (31, 7)
    assert_bytes(bench.read_host(1), speed_report(1), '8x fallback')
    assert_bytes(bench.read_host(2), b''.join(bytes((0x90, 52 + i, 64)) for i in range(4)),
                 'second port notes during 8x fallback')
    verify_music(bench)
    assert diagnostics(bench, 1, 1, 2) == (1, 0, 0, 0)
    print('8x reset framing error returned P1 to 1x within 400 ms; P2 held 4x and every note.', flush=True)


def force_normal(bench):
    bench.negotiate(4, (1,))
    bench.negotiate(2, (2,))
    # The restarted P1 peer is already at 1x. Its FE aliases to 80 until
    # the bridge switches. P2 remains at a genuine 2x and supplies clocks.
    alias, flags = sample_single_sense(4)
    bench.input_din(1, bytes((alias,)), flags)
    set_one = bytes.fromhex('f0 00 20 3c 04 00 03 01 f7')
    bench.send_host((1, bench.packetize(set_one)))
    for _ in range(5):
        bench.input_din(2, bytes.fromhex('fe f8'))
        bench.run(100)
    assert (bench.divisor(1), bench.divisor(2)) == (31, 15)
    assert_bytes(bench.read_host(1), speed_report(1), 'forced normal rate')
    assert_bytes(bench.read_host(2), b'\xf8' * 5, 'other port during forced normal')
    verify_music(bench)
    assert diagnostics(bench, 1, 1, 3) == (0, 0, 0, 0)
    print('Per-port host cap 1 restored a mismatched 4x port. P2 held 2x, received five clocks, '
          'and both ports delivered the next notes in and out.', flush=True)


def outgoing_dump_at_reset(bench):
    bench.negotiate(4, (1,))
    bench.send_host((1, bytes.fromhex('04 f0 7d 31 04 32 33 34')))
    bench.run(175)
    assert_bytes(bench.output_din(1, remove_sense=True), bytes.fromhex('f0 7d 31 32 33 34'),
                 'outgoing SysEx prefix at 4x')
    bench.clear()
    bench.input_din(1, b'\x00', fault=0x10)
    bench.run(10)
    bench.send_host((1, bytes.fromhex('07 35 36 f7 09 90 43 55')))
    bench.run(210)
    assert not bench.output_din(1) and bench.divisor(1) == 7
    bench.run(180)
    assert bench.divisor(1) == 31
    assert_bytes(bench.read_host(1), speed_report(1), 'fallback after a framing fault')
    assert_bytes(bench.output_din(1), bytes.fromhex('90 43 55'), 'fresh note after discarded suffix')
    verify_music(bench)
    assert diagnostics(bench, 1, 1, 2) == (1, 0, 0, 0)
    print('4x dump interrupted: no orphan tail reached 1x; next complete note exact.', flush=True)


def usb_suspend_flag(bench):
    # Exercise the firmware gate only. The stock suspend/wakeup interrupt,
    # stopped USB frames, OS sleep policy and driver rebinding need a bench.
    bench.status(1)
    bench.usb.mem[0xe1] |= 1   # UDINT.SUSPI
    bench.input_din(1, bytes.fromhex('90 40 55'))
    bench.run(450)
    assert not bench.read_host(1)
    bench.usb.mem[0xe1] &= ~1
    bench.run(180)
    assert bench.usb.mem[0x284]
    assert_bytes(bench.read_host(1), bytes.fromhex('90 40 55'), 'buffered note after suspend flag')
    verify_music(bench)
    print('450 ms modeled SUSPI gate: held note emerged on wake; both directions on both ports resumed.',
          flush=True)


def live_peer_during_full_ring(bench):
    screen = capture_oled(bench.main)
    bench.negotiate(7)
    bench.clear()
    start = bench.main.cycles
    bench.usb.pause_in_until = bench.usb.cycles + 1550 * CYCLES_PER_MS
    # The P1 sender stays at 8x, including correctly received sense every
    # ~100 ms, including when the host is blocked and the raw ring full.
    body = (bytes((37,)) * 2499 + b'\xfe') * 15
    bench.input_din(1, b'\xf0\x7d' + body + b'\xf7')
    for ms in range(100, 2401, 100):
        bench.main.inputs[2].append((start + ms * CYCLES_PER_MS, 0xfe, 0))
    last = bench.main.inputs[1][-1][0]
    for ms in range(100, 901, 100):
        bench.main.inputs[1].append((last + ms * CYCLES_PER_MS, 0xfe, 0))
    bench.run(1450, lambda: bench.divisor(1) == 31)
    assert bench.divisor(1) == bench.divisor(2) == 3
    assert bench.main.inputs[1] and bench.usb.cycles < bench.usb.pause_in_until
    assert not any(bench.main.overruns) and not bench.usb.overruns
    bench.run(700)
    assert bench.divisor(1) == bench.divisor(2) == 3
    surviving = bench.read_host(1)
    assert 12032 < len(surviving) < len(body) and surviving.endswith(b'\xf7')
    assert_bytes(surviving[:-1], (b'\xf0\x7d' + body.replace(b'\xfe', b''))[:len(surviving)-1],
                 'exact prefix before exhaustion')
    check_port(screen, 0, '8X', '', 'RX FULL')
    bench.main.inputs[1].clear()
    bench.main.inputs[2].clear()
    verify_music(bench)
    framing, overrun, full, usb_reset = diagnostics(bench, 1, 7, 0)
    assert (framing, overrun, usb_reset) == (0, 0, 0) and full >= 1
    check_port(screen, 0, '8X', 'TURBO')
    print('1550 ms host pause: both ports held 8x; RX FULL on affected port, exact prefix, recovery EOX '
          'and fresh bidirectional notes.', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    replay_args(parser)
    cases = {'normal': normal_idle_and_fault, 'quiet-warning': quiet_warning_expiry,
             'wrong-baud': wrong_baud, 'reset-8x': reset_from_8x,
             'partial': partial_message_at_reset,
             'force-normal': force_normal, 'outgoing-dump': outgoing_dump_at_reset,
             'suspend-flag': usb_suspend_flag, 'blocked-live': live_peer_during_full_ring}
    parser.add_argument('--case', choices=cases)
    args = parser.parse_args()
    for name, check in cases.items():
        if args.case is None or args.case == name:
            bench, _ = start_bench(parser, args)
            check(bench)


if __name__ == '__main__':
    main()
