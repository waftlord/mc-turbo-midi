#!/usr/bin/env python3
"""Reboot fresh ATmega2560 models with only EEPROM carried across resets."""

import argparse
from pathlib import Path
import shutil

from paired_avr_replay import Bench, PROJECT
from panel_replay import check_port
from thru_replay import check, push, raw
from thru_standalone import Standalone


def traffic(bench, enabled):
    sync = bytes.fromhex('fa f8 fb f8 fc')
    notes = bytes.fromhex('94 3c 70 84 3c 00')
    cc = bytes.fromhex('b0 08 46')
    bench.input_din(1, sync + notes + bytes.fromhex('b4 07 20'))
    bench.input_din(2, sync + cc + bytes.fromhex('90 24 50 80 24 00'))
    bench.run(12)
    bench.check(din1=cc if enabled else b'', din2=sync + notes if enabled else b'')


def replay(images, objdump):
    def boot(eeprom, labels):
        board = Standalone(images, objdump)
        board.main.eeprom[:] = eeprom
        board.run(300)
        board.check()  # No Start, notes or controllers generated on restore.
        for column, label in enumerate(labels):
            check_port(board.screen, column, '1X', '', label)
        assert board.main.eeprom_writes == 0 and board.main.eeprom == eeprom
        return board

    blank = bytes(range(256)) * 15 + bytes(range(192)) + b'\xff' * 64
    off = ('WAIT USB', 'WAIT USB')
    active = ('TO 2 SN', 'TO 1 C')
    board = boot(blank, off)
    traffic(board, False)
    push(board, 'A')
    push(board, 'BC')
    push(board, 'A')
    # Sequence zero has an inverse of 0xff, already present on erased EEPROM.
    assert board.main.eeprom_writes == 7, (board.main.eeprom_writes, board.main.eeprom[-64:])
    # Enable CC on the other row with a stream of clock bytes spanning
    # the entire save. Capture an uncommitted record for a power cut.
    clocks = b'\xf8' * 125
    board.input_din(1, clocks)
    board.main.buttons = 0xf7
    board.run(24)
    partial = bytes(board.main.eeprom)
    assert 7 < board.main.eeprom_writes < 15, board.main.eeprom_writes
    board.main.buttons = 0xff
    board.run(76)
    board.check(din2=clocks)
    traffic(board, True)
    saved = bytes(board.main.eeprom)
    assert saved[:-64] == partial[:-64] == blank[:-64]
    assert board.main.eeprom_writes == 15, board.main.eeprom_writes
    print('Two edits saved, 125 clocks delivered while writing, other EEPROM untouched.', flush=True)

    interrupted = boot(partial, ('TO 2 SN', ''))
    interrupted.input_din(1, b'\xfa\xf8\xfc')
    interrupted.input_din(2, b'\xb0\x08\x46')
    interrupted.run(8)
    interrupted.check(din2=b'\xfa\xf8\xfc')
    print('Power cut during edit restored the previous complete route.', flush=True)

    board = boot(saved, active)
    traffic(board, True)
    assert board.main.eeprom_writes == 0
    print('Cold boot restored both rows, exclusive sync and OLED labels without USB.', flush=True)
    recovery = Standalone(images, objdump)
    recovery.main.eeprom[:] = saved
    recovery.main.buttons = 0xdf  # PAGE held through reset
    recovery.run(120)
    traffic(recovery, False)
    assert recovery.main.eeprom_writes == 0 and recovery.main.eeprom == saved
    print('PAGE recovery suppressed routing and preserved settings.', flush=True)

    push(board, 'A', down_ms=1050)
    board.run(50)
    board.check()
    cleared = bytes(board.main.eeprom)
    # The complement of OFF (zero) is also 0xff and needs no programming.
    assert cleared[:-64] == blank[:-64]
    assert cleared[-48:-40] == bytes.fromhex('a7 4d 54 01 02 fd 00 ff'), cleared[-64:]
    assert board.main.eeprom_writes == 7, board.main.eeprom_writes
    traffic(boot(cleared, off), False)
    print('One-second clear persisted both rows off through another cold boot.')


def paired(images, objdump):
    # The newest complete slot after generation wrap has P2 as master,
    # with notes and controllers both ways. A newer corrupt route with
    # two masters must be ignored even if its complement looks correct.
    eeprom = bytearray([0xff]) * 4096
    eeprom[-8:] = bytes.fromhex('a7 4d 54 01 ff 00 01 fe')
    eeprom[-64:-56] = bytes.fromhex('a7 4d 54 01 00 ff 3e c1')
    eeprom[-56:-48] = bytes.fromhex('a7 4d 54 01 01 fe 3f c0')
    board = Bench(images, objdump, eeprom=eeprom)
    sync = bytes.fromhex('fa f8 fb f8 fc')
    one = bytes.fromhex('94 3c 70 b4 07 20 84 3c 00')
    two = bytes.fromhex('90 24 50 b0 08 46 80 24 00')

    def verify():
        board.input_din(1, sync + one)
        board.input_din(2, sync + two)
        board.send_host((1, raw(sync)))  # Duplicate host sync to the follower.
        board.run(14)
        check(board, din1=sync + two, din2=one, usb1=sync + one, usb2=sync + two)
        assert board.main.eeprom_writes == 0 and board.main.eeprom == eeprom

    verify()
    board.negotiate(7)
    verify()
    assert board.divisor(1) == board.divisor(2) == 3
    print('Stored P2 sync and bidirectional notes/CC passed before and after dual 8x negotiation.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--images', type=Path, default=PROJECT / 'build')
    parser.add_argument('--objdump', type=Path)
    parser.add_argument('--case', choices=('standalone', 'paired'))
    args = parser.parse_args()
    tool = args.objdump or shutil.which('avr-objdump') or (
        Path.home() / '.platformio/packages/toolchain-atmelavr/bin/avr-objdump')
    if args.case in (None, 'standalone'):
        replay(args.images, tool)
    if args.case in (None, 'paired'):
        paired(args.images, tool)
