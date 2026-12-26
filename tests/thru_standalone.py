#!/usr/bin/env python3
"""Boot the compiled ATmega2560 alone and exercise local thru without USB."""

import argparse
from pathlib import Path
import shutil

from avr_model import load_hex
from paired_avr_replay import Bench, CYCLES_PER_MS, PROJECT, assert_bytes, model_classes
from panel_replay import capture_oled, check_port, pixels
from thru_replay import push


class Standalone(Bench):
    """Use the usual DIN wires and timer, leaving UART0 completely unanswered."""

    def __init__(self, images, objdump):
        _, main_model = model_classes()
        image = images / 'megacommand-diy-dual-atmega2560-update.hex'
        self.main = main_model(load_hex(image, objdump, 'avr:6'))
        self.screen = capture_oled(self.main)

    def run(self, timeout_ms):
        deadline = self.main.cycles + timeout_ms * CYCLES_PER_MS
        while self.main.cycles < deadline:
            self.main.step()

    def check(self, din1=b'', din2=b''):
        assert not any(self.main.overruns), self.main.overruns
        for port, expected in ((1, din1), (2, din2)):
            assert self.divisor(port) == 31, f'P{port} left 1x'
            assert not self.main.inputs[port], f'P{port} DIN input still pending'
            assert_bytes(self.output_din(port), expected, f'P{port} standalone DIN OUT')
            self.main.outputs[port].clear()


def replay(bench):
    bench.run(300)
    for column in (0, 1):
        check_port(bench.screen, column, '1X', '', 'WAIT USB')
    clock = bytes.fromhex('fa f8 fb f8 fc')
    forward = bytes.fromhex('94 3c 70 b4 07 20 84 3c 00')
    reverse = bytes.fromhex('90 24 50 b0 08 46 90 24 00')
    bench.input_din(1, clock + forward)
    bench.input_din(2, clock + reverse)
    bench.run(10)
    bench.check()  # Both directions off after power-up.

    push(bench, 'A')
    push(bench, 'BCD')
    push(bench, 'A')
    push(bench, 'CD')
    bench.check()  # Enabling a route never generates a Start.
    for leader in (1, 2):
        if leader == 2:
            push(bench, 'B')  # The current selection is row 2.
        # Only realtime sync may cross the SysEx, in the selected direction.
        for port in (1, 2):
            bench.input_din(port, b'\xf0\x7d' + clock + b'\x01\xf7\xfe')
        bench.run(8)
        bench.check(din1=clock if leader == 2 else b'', din2=clock if leader == 1 else b'')
        bench.input_din(1, forward)
        bench.input_din(2, reverse)
        bench.run(10)
        bench.check(din1=reverse, din2=forward)
    print('No USB peer: cold boot, exclusive sync in both directions and simultaneous notes/CC passed.',
          flush=True)

    # The first attack plus 64 overlapping retriggers fit the voice table.
    # The next one must be rejected and all committed attacks released.
    attack = bytes.fromhex('94 3c 60')
    release = bytes.fromhex('84 3c 00')
    bench.input_din(1, attack * 66)
    bench.run(145)
    bench.check(din2=attack * 65 + release * 65)
    assert pixels('THRU ERR') in bench.screen[3], 'overflow not visible on the route page'
    bench.input_din(1, forward)
    bench.input_din(2, clock + reverse)
    bench.run(14)
    bench.check(din1=clock + reverse, din2=forward)
    print('Standalone overload: 65 attacks released, THRU ERR visible, fresh traffic intact.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--images', type=Path, default=PROJECT / 'build')
    parser.add_argument('--objdump', type=Path)
    args = parser.parse_args()
    objdump = args.objdump or shutil.which('avr-objdump') or (
        Path.home() / '.platformio/packages/toolchain-atmelavr/bin/avr-objdump')
    replay(Standalone(args.images, objdump))


if __name__ == '__main__':
    main()
