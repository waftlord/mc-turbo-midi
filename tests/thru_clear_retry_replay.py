#!/usr/bin/env python3
"""Retry a deliberate clear when one host dump was too recent at the first hold."""

import argparse
from hashlib import sha256

from paired_avr_replay import CYCLES_PER_MS, replay_args, start_bench
from thru_replay import check, push


def idle_ticks(bench, ticks, full_speed):
    """Compress only quiet parts of the hold. Execute every Timer1 interrupt."""
    if full_speed:
        bench.run(ticks)
        return
    # The main model normally schedules its next compare 16,000 cycles from
    # Timer1 vector entry. Cut the gap to 1,000 cycles during the two waits.
    # Both processors keep running, including the normal USB and UART models.
    main = bench.main
    interrupt = main.interrupt
    elapsed = 0

    def accelerated(vector):
        nonlocal elapsed
        if vector == 0x44:
            elapsed += 1
            if elapsed < ticks:
                main.next_timer = main.cycles + CYCLES_PER_MS // 16
        interrupt(vector)

    main.interrupt = accelerated
    try:
        bench.run(ticks // 8 + 5, lambda: elapsed == ticks)
        assert elapsed == ticks, 'Timer1 replay timed out'
    finally:
        main.interrupt = interrupt


def replay(bench, full_speed):
    for keys in ('A', 'BCD', 'A', 'CD'):
        push(bench, keys)
    # Two channels in each direction, repeated attacks, sustain, sostenuto
    # and hold 2. The expected wire data includes one release per attack.
    one = bytes.fromhex('94 3c 4f 92 30 42 94 39 71 94 3c 64 b4 40 7f b2 40 7f b2 45 7f')
    two = bytes.fromhex('98 36 70 98 36 30 9c 34 70 b8 40 7f b8 45 7f bc 42 7f')
    free1 = bytes.fromhex('f7 b8 40 00 bc 42 00 b8 45 00 88 36 00 88 36 00 8c 34 00')
    free2 = bytes.fromhex('f7 b2 40 00 b4 40 00 b2 45 00 84 3c 00 82 30 00 84 39 00 84 3c 00')
    bench.input_din(1, one)
    bench.input_din(2, two)
    bench.run(16)
    check(bench, din1=two, din2=one, usb1=one, usb2=two)

    # Start both host dumps without EOX. The first hold must only break the
    # quiet P1 dump. P2 receives a continuation just before the clear edge.
    first, second = bytes.fromhex('f0 7d 01'), bytes.fromhex('f0 7d 02')
    bench.send_host((1, b'\x04' + first), (2, b'\x04' + second))
    bench.main.buttons = 0xfe
    bench.run(28)
    idle_ticks(bench, 924, full_speed)
    check(bench, din1=first, din2=second)
    continuation = bytes.fromhex('03 04 05')
    bench.send_host((2, b'\x04' + continuation))
    bench.run(95)
    bench.main.buttons = 0xff
    bench.run(24)
    check(bench, din1=free1, din2=continuation)
    print('First hold: quiet P1 terminated once, 3 pedals and 3 attacks released. '
          'P2 continuation preserved, no premature EOX or release.', flush=True)

    # Local routing is already disabled. Clock and new channel events still
    # reach USB, but cannot cross to DIN or add to the release debt.
    probe1 = bytes.fromhex('f8 94 37 40 b4 08 04')
    probe2 = bytes.fromhex('fb 98 34 60 b8 09 02')
    bench.input_din(1, probe1)
    bench.input_din(2, probe2)
    bench.run(12)
    check(bench, usb1=probe1, usb2=probe2)

    # Wait past the 750 ms host-idle guard. Merely crossing that limit must
    # not close the dump. A second deliberate hold must work with routes off.
    bench.main.buttons = 0xfe
    bench.run(28)
    idle_ticks(bench, 924, full_speed)
    bench.run(35)
    check(bench)
    bench.run(58)
    bench.main.buttons = 0xff
    bench.run(24)
    check(bench, din2=free2)
    print('Second hold with routes off: no automatic timeout, P2 terminated once, '
          '3 pedals and 4 attacks released. P1 stayed silent.', flush=True)

    # Late fragments and terminators cannot escape into the next transfer.
    late = bytes.fromhex('04 06 07 08 05 f7 00 00')
    clean1, clean2 = first + b'\xf7', second + b'\xf7'
    bench.send_host((1, late + bench.packetize(clean1)), (2, late + bench.packetize(clean2)))
    bench.input_din(1, probe1)
    bench.input_din(2, probe2)
    bench.run(16)
    check(bench, din1=clean1, din2=clean2, usb1=probe1, usb2=probe2)
    print('Late continuations and EOX discarded. Both fresh USB transfers and DIN input copies '
          f'intact. No link losses or UART overruns. Modeled {bench.main.cycles / CYCLES_PER_MS:.1f} ms.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    replay_args(parser)
    parser.add_argument('--full-speed', action='store_true', help='use nominal Timer1 throughout')
    args = parser.parse_args()
    for name in ('megacommand-diy-dual-atmega2560-update.hex', 'megacommand-diy-dual-atmega16u2-dfu.hex'):
        print(name, sha256((args.images / name).read_bytes()).hexdigest())
    print('Nominal timers throughout.' if args.full_speed else
          'Timer1 accelerated 16x for 924 idle ticks per hold. Normal clocks at both clear edges.',
          flush=True)
    bench, _ = start_bench(parser, args)
    replay(bench, args.full_speed)


if __name__ == '__main__':
    main()
