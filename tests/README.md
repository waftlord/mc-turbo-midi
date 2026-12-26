# MegaCommand DIY v1.1.0 tests

Run the commands from the repository root in one shell. The software tests use synthetic MIDI and the two release HEX files in `build/`. They neither open MIDI ports nor flash a board. Only the [physical checks](#physical-checks-on-macos) require hardware.

## Verify the release and build from source

Use Python 3.10+, PlatformIO Core and a C++11 compiler with undefined-behavior and bounds sanitizers. Leave Python assertions enabled. PlatformIO installs the AVR toolchain pinned in [platformio.ini](../platformio.ini). The first build may need network access.

```sh
set -e
if command -v sha256sum >/dev/null 2>&1; then
  sha256sum -c SHA256SUMS
else
  shasum -a 256 -c SHA256SUMS
fi
out=$(mktemp -d)
PLATFORMIO_BUILD_DIR="$out/pio" pio run -e megacommand_diy
export PATH="${PLATFORMIO_CORE_DIR:-$HOME/.platformio}/packages/toolchain-atmelavr/bin:$PATH"
elf="$out/pio/megacommand_diy/firmware.elf"
cmp "$out/pio/megacommand_diy/firmware.hex" build/megacommand-diy-dual-atmega2560-update.hex
```

Both checksums should report **OK**. A silent `cmp` confirms that the clean ATmega2560 build matches the release. The ATmega16U2 image is already included. To rebuild that image too, follow [Build from source](../README.md#build-from-source).

For replay alone, use Python and AVR binutils with `avr-objdump` on `PATH`. Pass `--images /path/to/build` to select a different matched pair. Keep the release filenames. The panel probe needs the AVR compiler, and the profiling and bank tests need the matching ATmega2560 ELF.

## Native tests and panel

```sh
for suite in thru_settings_test thru_test thru_stress bridge_stream_stress transport_test idle_time_audit; do
  c++ -std=c++11 -O2 -Wall -Wextra -Werror -pedantic -fsanitize=undefined,bounds \
      -fno-sanitize-recover=all -Itests/native -Isrc "tests/$suite.cpp" src/TurboLink.cpp -o "$out/$suite"
  "$out/$suite"
done
python3 -B tests/panel_replay.py
```

The native suites cover all 2,304 transitions between legal Thru configurations, interrupted EEPROM writes, running status, overlapping notes, pedal cleanup, overload, USB framing, Turbo negotiation and 72-hour simulated timer schedules. Some suites exit silently on success. The panel probe compiles the renderer and checks the OLED pixels, LEDs, switch debounce, all 48 route combinations on each row, hold-to-clear and timer wrap.

## Thru and saved settings

The AVR model executes the compiled firmware instructions. It observes DIN bytes at the modeled transmitter and USB events at the endpoint banks. The standalone tests leave the USB controller disconnected.

```sh
for test in thru_replay thru_standalone thru_power_replay thru_load_replay thru_fault_replay \
            thru_abandoned_replay thru_clear_retry_replay thru_session_replay thru_burst_replay; do
  python3 -B "tests/$test.py" --images build
done
python3 -B tests/thru_abandoned_replay.py --images build --protect-dumps
```

- **Power cycling.** Each new processor model inherits only the saved EEPROM. The test checks interrupted saves, restored traffic and labels, PAGE-held recovery, a persisted clear and both ports at 8×.
- **Held notes.** A deliberate one-second A hold can close a silent, abandoned host dump when a release is pending. The protection case checks that a live dump and an unrelated paused dump survive. The retry test accelerates idle timer intervals. Pass `--full-speed` to `thru_clear_retry_replay.py` for nominal timing throughout.
- **USB reset.** Without a hold, an open SysEx can delay local releases until USB returns. The session test reports this as a warning and checks the eventual releases and fresh traffic. Add `--require-offline-release` to make this known limitation fail the test.
- **Overload.** The burst test deliberately drives consecutive clock bytes from an 8× source into a 1× output. It checks the warning, transport order and key cleanup.

### Mixed-rate performance

```sh
python3 -B tests/thru_performance_replay.py --images build --groups-at-120-bpm 5
python3 -B tests/thru_performance_replay.py --images build --groups-at-120-bpm 10 --characterize-overload
```

The first workload sends 1,440 local events per second in each direction with P1 at 4×, P2 at 8×, a 120 ms host read pause and each port leading sync in turn. The second doubles the event rate. `--characterize-overload` allows local drops only with **THRU ERR** and still checks message order, releases, host CCs, USB copies, exact sync and fresh traffic. For dense clock trials, replace the groups option with `--interval 8`, `--interval 4` or `--interval 2 --characterize-overload`. The interval is in milliseconds.

## Shared bridge regressions

```sh
for scenario in cold return 2x 4x 8x mixed stress burst interruption realtime; do
  python3 -B tests/paired_avr_replay.py --images build --case "$scenario"
done
for test in din_rx_fault_replay negotiation_fault_replay panel_controls_replay idle_reset_audit \
            usb_transport_replay active_usb_setup usb_reconfiguration cdc_setup_replay recovery_replay; do
  python3 -B "tests/$test.py" --images build
done
```

The longer replays can take time. Use `--help` for individual cases. For example, `python3 -B tests/idle_reset_audit.py --images build --case reset-8x` checks recovery on one port while the other stays active.

| Area | What to check |
| --- | --- |
| SysEx | The synthetic Machinedrum fixture has four records of 1,176, 1,176, 873 and 813 bytes. The paired and DIN receive tests also accept a matching capture as a positional argument. The realtime case checks the USB bank split that protects legacy CoreMIDI captures. |
| Timers and faults | Missing or simultaneous requests, the silent Machinedrum upgrade receiver, partial messages, coalesced UART faults, read-only speed queries, live MIDI during recovery and quiet peer loss. |
| USB backpressure | At dual 8×, a 600 ms host pause must preserve both 15,000-byte dumps. The 800 ms case intentionally exhausts the buffers and checks each surviving prefix, one recovery terminator and the next message. |
| USB control and upload | Descriptor reads under load, configuration changes, serial sign-on, failed upload and retry, held PAGE, a late baud change and MIDI re-enumeration. The simulated bootloader supplies replies. |
| Production panel | Physical button inputs modeled on the release HEX, independent speed-cap previews, failed negotiation and fresh notes on both routes. |

### Comparing compiled images

```sh
python3 -B tests/compact_bank_replay.py --images build --elf "$elf"
python3 -B tests/profile_avr.py --images build --elf "$elf" --case stress --output "$out/stress.json"
python3 -B tests/din_start_sweep.py --images build --full > "$out/din.jsonl"
```

The bank test exercises 68 combinations of clock position, starting port and ring position. The profiler checks ELF and HEX agreement, then measures throughput, latency, interrupt time, sampled queue peaks and observed stack margin. The stress case pauses USB IN for 128 ms. Use `--case 8x` for the shorter fixture. Timing runs measure host-to-DIN delay from USB bank admission to byte completion and DIN-to-host delay from byte completion to host read. These are model measurements. Physical timing, electrical noise and host-driver scheduling need a bench run.

For a comparison, first run the same harness on the reference pair with its own ELF and separate output paths. Use `--check-stress-against reference.json` to require the first DIN byte, p99 and maximum within-record gap to match or improve on the reference. Keep `--stall-ms` and `--first-descriptor-ms` identical. The 14-schedule sweep accepts `--baseline reference.jsonl`. To trace USB banks, byte credits and internal framing, run `python3 -B tests/prefill_trace.py --images /path/to/reference/build --images build`.

### Earlier images

`idle_reset_audit.py` expects the stable v1.1.0 diagnostic reply by default. For older pairs, pass `--images` with the corresponding directory and select `--v104` for v1.0.4, `--thru` for v1.1.0 RC1 or `--thru-rc2` for RC2. Only RC1 needs `--characterize-rc1` in the abandoned-dump test. Saved routing starts with RC2. To model an upgrade from an [older release](../README.md#release-archive), run `python3 -B tests/recovery_replay.py --from-images /path/to/older/build --images build`.

## Physical checks on macOS

### Passive dump comparison

Compile the capture utility, then start the same saved Machinedrum or Monomachine dump on the instrument after **Armed** appears for each take. Keep unrelated MIDI traffic off. The example compares Port 2 and its simultaneous MIDI 1.0 UMP capture.

```sh
bench_dir=$(mktemp -d)
clang -O2 -fblocks -framework CoreMIDI -framework CoreFoundation \
  tests/passive_coremidi_capture.c -o "$bench_dir/capture"
"$bench_dir/capture" "$bench_dir/first" 120
"$bench_dir/capture" "$bench_dir/repeat" 120
python3 -B tests/compare_elektron_dump.py "$bench_dir/first-port2.midistream" \
  "$bench_dir/repeat-port2.midistream" --ump "$bench_dir/repeat-port2-ump.txt"
```

The comparison checks record boundaries, every non-realtime byte, stored lengths, checksums and interleaved clock counts for the [bench formats](../BENCH_SYSEX.md).

### Physical 1× DIN loopback (macOS)

Disconnect instruments and use isolated cables from OUT 1 to IN 2 and OUT 2 to IN 1. Set both ports to fixed 1×. Disable DAW echo and clock, and check that both local Thru rows are off. Holding A for one second clears **and saves** both rows. Record any settings you plan to restore.

The first block generates and validates port-specific 4,038-byte fixtures offline. Each record uses the noncommercial manufacturer ID `7D`.

```sh
bench_dir=$(mktemp -d)
clang -std=c11 -Wall -Wextra -Werror tests/physical_loopback.c \
  -framework CoreMIDI -framework CoreFoundation -o "$bench_dir/loopback"
"$bench_dir/loopback" --generate 'MegaCMD Port 1' "$bench_dir/p1.syx"
"$bench_dir/loopback" --generate 'MegaCMD Port 2' "$bench_dir/p2.syx"
"$bench_dir/loopback" --check 'MegaCMD Port 1' 'MegaCMD Port 2' "$bench_dir/p1.syx"
```

These commands send the fixtures over the physical DIN cables. For a same-port loop, use that port's name for both arguments.

```sh
"$bench_dir/loopback" --run 'MegaCMD Port 1' 'MegaCMD Port 2' "$bench_dir/p1.syx" "$bench_dir/p1.midistream"
"$bench_dir/loopback" --run 'MegaCMD Port 2' 'MegaCMD Port 1' "$bench_dir/p2.syx" "$bench_dir/p2.midistream"
```

Use fresh capture filenames for each run. The tool requires 500 ms of initial silence, an exact byte match and at least 600 ms of trailing silence within a seven-second deadline. Host timestamps include USB and CoreMIDI scheduling.
