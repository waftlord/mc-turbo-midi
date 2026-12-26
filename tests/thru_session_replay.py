#!/usr/bin/env python3
"""Reset the USB bus mid-performance on the compiled dual bridge images."""

import argparse

from paired_avr_replay import CYCLES_PER_MS, SREG, assert_bytes, replay_args, speed_report, start_bench
from thru_replay import check, push


def disconnect(bench):
    """Signal a bus reset and leave both data endpoints unconfigured."""
    usb = bench.usb
    assert usb.mem[0x284] and not usb.host_out
    usb.signal_usb_reset()
    bench.run(10, lambda: usb.mem[SREG] & 0x80 and usb.mem[0xe2] & 8)
    assert usb.mem[SREG] & 0x80 and usb.mem[0xe2] & 8
    usb.run_isr(0x2c)
    bench.run(4)
    assert usb.mem[0x3e] == 2 and usb.endpoints[0].enabled
    assert not usb.endpoints[1].enabled and not usb.endpoints[2].enabled
    # The MIDI foreground can defer invalidating its internal session until
    # the host configures the endpoints again. Count losses after recovery.


def reconnect(bench):
    """Readdress and reconfigure the 16U2, then wait for both rate reports."""
    usb = bench.usb
    assert not usb.in_wire and not usb.endpoints[2].enabled
    bench.run(5, lambda: usb.mem[SREG] & 0x80)
    usb.control(bytes.fromhex('00 05 05 00 00 00 00 00'))
    usb.control(bytes.fromhex('00 09 01 00 00 00 00 00'))
    bench.run(135, lambda: len(usb.in_wire) >= 24)
    bench.run(8)
    assert usb.mem[0x284] and usb.endpoints[1].enabled and usb.endpoints[2].enabled
    for port in (1, 2):
        assert_bytes(bench.read_host(port), speed_report(1), f'P{port} new USB session')
        assert bench.divisor(port) == 31, 'USB reset changed DIN rate'
    assert not usb.overruns and not any(bench.main.overruns)
    bench.check_usb_banks()


def outputs(bench, one, two):
    assert_bytes(bench.output_din(1), one, 'P1 DIN OUT')
    assert_bytes(bench.output_din(2), two, 'P2 DIN OUT')


def replay(bench):
    bench.run(210)
    for keys in ('A', 'BCD', 'A', 'CD'):
        push(bench, keys)
    md = bytes.fromhex('94 3c 55')
    mnm = bytes.fromhex('90 24 65')
    off_md = bytes.fromhex('84 3c 00')
    off_mnm = bytes.fromhex('80 24 00')
    bench.input_din(1, b'\xfa' + md)
    bench.input_din(2, mnm)
    bench.run(10)
    check(bench, din1=mnm, din2=b'\xfa' + md, usb1=b'\xfa' + md, usb2=mnm)

    # A normal bus reset must not cut off local releases or block new notes.
    disconnect(bench)
    bench.input_din(1, b'\xf8' + off_md + md)
    bench.input_din(2, off_mnm + mnm)
    bench.run(10)
    outputs(bench, off_mnm + mnm, b'\xf8' + off_md + md)
    push(bench, 'B')  # Move sync to the selected P2 row while USB is absent.
    bench.input_din(1, b'\xf8')
    bench.input_din(2, b'\xfb\xf8\xfc')
    bench.run(8)
    expected1 = off_mnm + mnm + b'\xfb\xf8\xfc'
    expected2 = b'\xf8' + off_md + md
    outputs(bench, expected1, expected2)
    reconnect(bench)
    outputs(bench, expected1, expected2)  # No synthetic notes or transport.
    bench.clear()
    print('USB reset with held notes passed. Both DIN routes played through the outage, '
          'sync moved to P2, and neither USB input replayed stale events.', flush=True)

    # Force *open* host SysEx onto both DIN wires by outlasting prefill.
    prefixes = [bytes((0xf0, 0x7d, p, 1, 2, 3)) for p in (1, 2)]
    bench.send_host(*((p, b'\x04' + data[:3] + b'\x04' + data[3:])
                      for p, data in enumerate(prefixes, 1)))
    bench.run(165)
    outputs(bench, *prefixes)
    disconnect(bench)
    bench.input_din(1, off_md)
    bench.input_din(2, b'\xf8\xfc' + off_mnm)
    off_at = {p: bench.main.inputs[3 - p][-1][0] for p in (1, 2)}
    bench.run(120)
    before_reconnect = bench.main.cycles
    assert_bytes(bytes(b for b in bench.output_din(1) if b >= 0xf8), b'\xf8\xfc',
                 'sync during offline SysEx')
    assert not any(b >= 0xf8 for b in bench.output_din(2))
    reconnect(bench)
    deferred = []
    for p, release in ((1, off_mnm), (2, off_md)):
        wire = bench.main.outputs[p]
        payload = bytes(b for _, b in wire if b < 0xf8)
        assert_bytes(payload, prefixes[p - 1] + b'\xf7' + release, f'P{p} close before release')
        assert_bytes(bytes(b for _, b in wire if b >= 0xf8), b'\xf8\xfc' if p == 1 else b'',
                     f'P{p} sync through reconnect')
        end = wire[-1][0]
        delay = (end - off_at[p]) / CYCLES_PER_MS
        if end > before_reconnect:
            deferred.append(p)
        print(f'P{p} interrupted host SysEx, local Note Off completed after {delay:.3f} ms '
              f'({"after USB reconfiguration" if end > before_reconnect else "while offline"}).',
              flush=True)
    bench.clear()

    # Old-session continuations must not arrive on either physical output.
    tail = bytes.fromhex('04 04 05 06 05 f7 00 00')
    clean = [prefix + b'\xf7' for prefix in prefixes]
    bench.send_host(*((p, tail + bench.packetize(data)) for p, data in enumerate(clean, 1)))
    bench.run(12)
    outputs(bench, *clean)
    assert not bench.usb.in_wire
    bench.clear()
    first = md + bytes.fromhex('b4 07 32') + off_md
    second = b'\xfa' + mnm + bytes.fromhex('b0 08 47') + off_mnm
    bench.input_din(1, first)
    bench.input_din(2, second)
    bench.run(15)
    outputs(bench, second, first)
    assert_bytes(bench.read_host(1), first, 'fresh P1 host input')
    assert_bytes(bench.read_host(2), second, 'fresh P2 host input')
    assert not bench.usb.overruns and not any(bench.main.overruns)
    assert bench.usb.link_losses == 2 and bench.usb.mem[0x284]
    bench.check_usb_banks()
    print('Two injected USB resets, two recoveries, zero UART overruns. Fresh host SysEx, '
          'local notes, CC, sync and USB copies passed.', flush=True)
    return deferred


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    replay_args(parser)
    parser.add_argument('--require-offline-release', action='store_true',
                        help='fail if an open USB SysEx delayed a release until USB returned')
    args = parser.parse_args()
    bench, _ = start_bench(parser, args)
    deferred = replay(bench)
    if deferred:
        print(f'WARNING: Interrupted SysEx held releases on ports {deferred} until USB returned.')
        if args.require_offline_release:
            parser.exit(1, 'Offline release deadline missed.\n')


if __name__ == '__main__':
    main()
