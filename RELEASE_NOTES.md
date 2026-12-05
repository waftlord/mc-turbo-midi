# v1.0.4 — Turbo link stability

v1.0.4 retains Turbo during ordinary idle and recoverable UART faults, using the original TM-1's receive-activity policy. It promotes the working RC3 candidate to a stable release; the application changes from RC3 only in its version identification and splash label.

## Changes

- Every fresh clean DIN byte refreshes link liveness at the UART, including Clock, channel/system messages, SysEx and Active Sensing. Receive-buffer exhaustion cannot hide continuing wire activity from the watchdog; draining stale queued data cannot prolong it.
- An isolated receive fault keeps the negotiated baud. Outgoing payload waits for clean input while keepalives continue and clean incoming messages remain receivable. Fresh clean activity resumes output at the same rate.
- The receive watchdog allows 400 ms from the last good evidence, tolerating one missed 150 ms sensing byte plus jitter. Repeated faults do not extend it. Negotiation confirmation retains its separate 300 ms deadline; explicit recovery uses a 450 ms quiet guard.
- A lost peer returns quietly to 1×. After an MD power cycle, enable Turbo again with PAGE/SHIFT or an explicit host rate request. Both the original TM-1 and private rate queries are read-only. The local RC2 candidate's perpetual reconnect loop is removed.
- Per-port diagnostics, warning recovery and partial-message cleanup from RC1 are retained. The stable version reply contains `01 00 04 00`; the splash reads **1.0.4**.

## Install

Download the complete installation ZIP from [v1.0.4](https://github.com/waftlord/mc-turbo-midi/releases/tag/v1.0.4). It includes both HEX images, matching checksums, source, tests, licenses and the original DFU header photo. Separate HEX files and a release-wide SHA-256 manifest are also provided.

From a matched v1.0.2, v1.0.3 or v1.0.4 candidate installation, flash only the ATmega2560 application. The ATmega16U2 image is unchanged: SHA-256 `85941b0d4a84c804a2166eabf48617e059c6cfed9650e85a22aaa72806ef10df`. Fresh installations and v1.0.0/v1.0.1 need both included images. [Installation guide](README.md#install-on-megacommand-diy) · [Checks and rollback](TEST_FIRMWARE.md)

## Verification

The final stable images are built from a source snapshot with the pinned AVR toolchain and warnings treated as errors. The ATmega2560 application uses 25,838 flash bytes and 2,846 bytes of static SRAM; 219,922 application flash bytes remain. The release validation covers both native state-machine suites, all 12 paired-AVR idle/reset cases, negotiation and silent-loader recovery, the panel controls and dual-port 8× stress replay. The release manifest and complete ZIP are checked before publication.

The functionally identical RC3 was flashed onto a physical MegaCMD DIY with read-back verification of all 25,842 application bytes. Both USB MIDI pairs reported the correct version on their own ports with zero diagnostic counters. Through DIN Port 1, the MD negotiated 4× and replied to six read-only requests during the approximately 30-second check. It retained 4× and zero counters after the MIDI client closed and reopened. Subsequent user testing reported the stability issue resolved.

Port 2's physical DIN test was deferred because nothing was connected; both ports are exercised in the compiled paired-AVR replay. The physical checks do not constitute an overnight soak or a direct hardware comparison with a TM-1. [Test commands and model limits](tests/README.md) · [TM-1 reference and timing deductions](TM1_REFERENCE.md)

The activity policy shares the TM-1's decoded-byte ambiguity: valid-looking wrong-baud aliases can hold a stale rate until a quiet gap or an explicit recovery request. A confirmed silent MD upgrade loader intentionally keeps its rate while waiting. Interrupted transfers must be retried and checked by the MIDI application.

## Previous versions

The [release archive](README.md#release-archive) retains every published version's original tags, firmware and checksums. RC1 is superseded by v1.0.4. RC2 and RC3 were local candidates; their existing local artifacts are preserved. The [historical DIN recovery audit](DIN_RECOVERY_AUDIT.md) records the earlier findings and the watchdog policy that v1.0.4 supersedes.
