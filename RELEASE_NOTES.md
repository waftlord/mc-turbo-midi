# v1.1.0 — Saved MIDI Thru for MegaCommand DIY

Route sync, notes and controllers directly between two DIN devices, with or without a USB host. Thru settings survive a power cycle. Both USB MIDI pairs and independent Turbo rates up to 8× remain available.

## Controls

Push **A** to open Thru and switch between **1 TO 2** and **2 TO 1**. Push **B** to select one clock source for MIDI Clock, Start, Continue and Stop. Push **C** for notes and **D** for CC 0–119. Notes and controllers can travel in both directions. Local sync suppresses competing USB clock and transport to the follower. Disable other MIDI echo paths to prevent loops.

The speed view shows each active route. **TO 2 S** means P1 sends sync to P2. **TO 1 NC** means P2 sends notes and controllers to P1. [Two-instrument setup](TEST_FIRMWARE.md#check-local-thru)

- **Saved routes** — Both rows save automatically in the last 64 bytes of ATmega2560 EEPROM. Allow about 100 ms after editing or clearing and let any Turbo negotiation finish before removing power. An interrupted save can restore the preceding complete configuration. Without a valid save both rows start off.
- **Startup** — Each DIN link starts at 1×. The bridge restores the routing switches without replaying notes, pedal state or transport. PAGE-held update mode bypasses saved routing and leaves the settings intact.
- **Clear and recover** — Hold A for one second to save both rows off and release tracked notes and pedals. Stop playback separately. If a host SysEx stalls and blocks releases, cancel the sender, wait at least 750 ms after its last payload and hold A. Repeat the hold if the output was busy. A qualifying paused dump can be cut short. Clear routes before OS transfers. [Recovery conditions](PROTOCOL.md#congestion-and-interrupted-dumps)

## Install

Download the [complete installation ZIP](https://github.com/waftlord/mc-turbo-midi/releases/download/v1.1.0/MegaCommand-DIY-Dual-Turbo-MIDI-v1.1.0.zip) for both images, matching checksums, source, tests, licenses and the DFU header photo. The [release page](https://github.com/waftlord/mc-turbo-midi/releases/tag/v1.1.0) also provides individual images and a SHA-256 manifest for all downloadable assets.

From a matched v1.0.2, v1.0.3, v1.0.4 or 1.1.0 candidate bridge, update only the ATmega2560. Fresh installations and v1.0.0 or v1.0.1 bridges need both images. The splash reads **1.1.0** and the diagnostic version is `01 01 00 00`. [Installation guide](README.md#install-on-megacommand-diy) · [Verification and rollback](TEST_FIRMWARE.md)

| Image | SHA-256 |
| --- | --- |
| ATmega2560 application | `03243a64323109b06c140636f4ebc1f59a9a17597dd39cd4f8d62c6c38c3d1b6` |
| ATmega16U2 USB, unchanged | `85941b0d4a84c804a2166eabf48617e059c6cfed9650e85a22aaa72806ef10df` |

## Verification

The stable application uses 32,550 bytes of program space and 4,620 bytes of internal SRAM before stack usage. It differs from the tested 1.1.0 RC2 source only in the splash label, its centering and the diagnostic version. RC2 was installed on a physical MegaCommand DIY with full flash readback. Both USB MIDI input and output pairs returned. The stable build was checked in software. Physical power interruption and instrument timing remain bench checks.

- The six native test suites ran with bounds and undefined-behavior checks. They covered 2,304 transitions among 48 valid configurations, 7,665,408 simulated interrupted byte writes, rapid edits, note and pedal cleanup, USB framing and 72 hours of simulated timer schedules. The OLED probe exercised both row selections for all configurations.
- The stable firmware replay covered saved routes with and without USB, interrupted saves, saved OFF, PAGE-held startup, dual 8× negotiation and recovery from receive faults. Holding A cleared a stalled dump with pending releases while active and unrelated dumps remained intact.
- The mixed 4×/8× trial passed in both sync directions at 120 BPM, 1,440 local events per second each way and a 120 ms pause in host reads. The dual 8× transfer trial delivered all 24,070 bytes to USB and 24,068 bytes to DIN per port during a 128 ms host read pause.

**Limits** — A blocked output or excessive traffic can drop local events and show THRU ERR. The RC2 overload trial at 2,880 local events per second each way dropped notes and controllers while preserving the tested sync stream and releasing forwarded notes. A faster source can also exhaust a slower output's clock queue. Without a deliberate clear, an open host SysEx can delay note releases until the sender finishes or USB reconnects. Restart interrupted dumps from the beginning and verify them.

[Reproduce the tests](tests/README.md) · [Protocol and limits](PROTOCOL.md) · [Archived releases](README.md#release-archive)
