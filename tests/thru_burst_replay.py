#!/usr/bin/env python3
"""Stress the compiled 2560's local sync FIFO and voice cleanup, with no USB peer."""

import argparse
from hashlib import sha256
from pathlib import Path
import shutil

from paired_avr_replay import CYCLES_PER_MS, PROJECT, assert_bytes, command
from panel_replay import pixels
from thru_replay import push
from thru_standalone import Standalone


def expect(bench, din1=b'', din2=b'', *, settled=False):
    assert not any(bench.main.overruns), bench.main.overruns
    for port, expected in ((1, din1), (2, din2)):
        assert not bench.main.inputs[port], f'P{port} still receiving'
        # Periodic link-local FE on P1 is expected after the handshake.
        assert_bytes(bench.output_din(port, remove_sense=settled and port == 1), expected,
                     f'P{port} DIN OUT')
        bench.main.outputs[port].clear()


def start_fast_source(bench):
    # PAGE on the panel starts an actual DIN negotiation without a USB host.
    # A peer certifying 8x uses the same baud for the test and payload.
    bench.main.buttons = 0xdf
    bench.run(25)
    bench.main.buttons = 0xff
    expect(bench, command(0x10))
    pattern = b'\x55' * 4 + bytes(4)
    for request, reply, delay in (
        (command(0x11, bytes.fromhex('25 00 25 00')), command(0x12, b'\x07\x07'), 12),
        (command(0x13), bytes(16) + command(0x14, pattern), 9),
        (command(0x15, pattern), command(0x16), 6),
        (command(0x17), b'\xfe', 15),
        (b'\xfe', b'', 5),
    ):
        bench.input_din(1, request)
        bench.run(delay)
        expect(bench, reply)
    assert (bench.divisor(1), bench.divisor(2)) == (3, 31)
    print('Negotiated 8x on P1 through PAGE. P2 remains at 1x. No USB connection.')


def burst(bench, before, count, after, voices):
    # A physically possible byte rate, with intentionally impossible musical
    # clock density. Saturate the seven-slot sync FIFO, ending with real Stop.
    source = b'\xfa\xfb' + before + b'\xf8' * count + b'\xfc' + after
    bench.input_din(1, source)
    stop_rx = next(t for t, byte, _ in bench.main.inputs[1] if byte == 0xfc)
    bench.run(13 if count <= 100 else 23)
    assert (bench.divisor(1), bench.divisor(2)) == (3, 31)
    wire = bench.output_din(2)
    clocks = wire.count(0xf8)
    assert 0 < clocks < count, f'expected sync saturation, got {clocks}/{count} clocks'
    assert_bytes(bytes(b for b in wire if b >= 0xf8), b'\xfa\xfb' + b'\xf8' * clocks + b'\xfc',
                 'transport order and Stop survival')
    assert_bytes(bytes(b for b in wire if b < 0xf8), voices, 'voice messages across sync saturation')
    stop_tx = next(t for t, byte in bench.main.outputs[2] if byte == 0xfc)
    latency = (stop_tx - stop_rx) / 16
    # At 1x, a byte takes 320 us. Two UART slots, seven queued bytes and
    # one byte of timing margin bound a Stop even with a full sync FIFO.
    assert 0 < latency < 3200, f'Stop delayed by {latency:g} us'
    assert pixels('THRU ERR') in bench.screen[3], 'expected a visible saturation warning'
    expect(bench, din2=wire, settled=True)
    return clocks, latency


def replay(bench):
    bench.run(280)
    push(bench, 'A')
    push(bench, 'BCD')
    start_fast_source(bench)
    sent = delivered = 0
    delays = []
    for index in range(14):
        key = 36 + index
        # A velocity-zero running-status release spans the full overload.
        # A second CC inherits the first one's status after the Stop.
        before = bytes((0x94, key, 90, key))
        after = bytes((0, 0xb4, 8, index, 9, index + 1))
        voices = before[:3] + bytes((0x94, key, 0)) + after[1:4] + b'\xb4' + after[4:]
        count = 50 + (index * 13) % 51
        clocks, delay = burst(bench, before, count, after, voices)
        sent += count
        delivered += clocks
        delays.append(delay)
    print(f'{len(delays)} saturated bursts: {delivered}/{sent} ticks forwarded, '
          f'all Start, Continue, Stop and {4 * len(delays)} voice messages delivered.')

    # With sustain and two attacks held, start a third running-status note.
    # Disable Notes while the data byte is missing and the sync FIFO is full.
    push(bench, 'A')
    bench.input_din(1, bytes.fromhex('b4 40 7f 94 34 55 34 45 34'))
    bench.run(8)
    expect(bench, din2=bytes.fromhex('b4 40 7f 94 34 55 94 34 45'), settled=True)
    bench.main.buttons = 0xfb  # C down. The actual change occurs after 16 ms of debounce.
    bench.run(13)
    clocks, delay = burst(bench, b'', 190, bytes.fromhex('41 b4 08 11 09 12 94 34 44'),
                          bytes.fromhex('b4 40 00 84 34 00 84 34 00 b4 08 11 b4 09 12'))
    delays.append(delay)
    bench.main.buttons = 0xff
    bench.run(20)
    push(bench, 'C')
    # The old partial note must not be resurrected after re-enabling.
    fresh = bytes.fromhex('fa f8 fb fc 94 3c 64 b4 07 32 84 3c 00')
    bench.input_din(1, b'\x3c\x20' + fresh)
    bench.run(10)
    expect(bench, din2=fresh, settled=True)
    assert pixels('THRU ERR') not in bench.screen[3], 'warning persisted after route change'
    print(f'Notes disabled mid-burst: sustain cleared, both releases sent, CC and fresh sync/notes '
          f'intact. {clocks}/190 ticks forwarded in that burst. {len(delays)} Stops survived, '
          f'worst delay {max(delays):g} us, zero UART overruns. '
          f'Simulated {bench.main.cycles / CYCLES_PER_MS:.1f} ms.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--images', type=Path, default=PROJECT / 'build')
    parser.add_argument('--objdump', type=Path)
    args = parser.parse_args()
    objdump = args.objdump or shutil.which('avr-objdump') or (
        Path.home() / '.platformio/packages/toolchain-atmelavr/bin/avr-objdump')
    image = args.images / 'megacommand-diy-dual-atmega2560-update.hex'
    print(f'ATmega2560 SHA-256 {sha256(image.read_bytes()).hexdigest()}', flush=True)
    replay(Standalone(args.images, objdump))


if __name__ == '__main__':
    main()
