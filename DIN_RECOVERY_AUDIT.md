# MegaCMD DIN recovery after Machinedrum resets and long idle periods

## v1.0.4 resolution: match the TM-1 live-link policy

The historical findings and proposed RC1 response below are retained as evidence. The v1.0.4 release adopts the RC3 policy following inspection of the original TM-1 1.05 firmware: every clean incoming wire byte refreshes liveness, a receive fault does not immediately abandon the negotiated baud, the receive watchdog allows 400 ms, and peer loss returns quietly to 1× without background retries. A host rate query is read-only. Explicit re-enabling is required after an MD power cycle.

This deliberately replaces RC1's stricter FE/SysEx-only reset-alias heuristic. Clock-only musical activity must not lose Turbo merely because no separate FE was sent. The trade-off is the same decoded-byte ambiguity as on the TM-1: continuous valid-looking wrong-baud bytes can hold a stale rate until a quiet gap. The new compiled regressions cover that behaviour, a quiet power-off, single faulty sensing bytes, channel/system traffic, and manual re-enabling. The original TM-1 archive/program hashes, timing deductions and analysis limits are recorded in [TM1_REFERENCE.md](TM1_REFERENCE.md). No original TM-1 binary is redistributed. [Current verification and release notes](RELEASE_NOTES.md)

## Historical v1.0.3 findings and RC1 proposal

The remaining findings and proposed criteria describe the earlier investigation. Their FE-only watchdog proposal was superseded by the policy above; the current regressions assert the v1.0.4 behaviour.

**Recommendation for the next firmware update.** Make an ordinary Turbo port return to usable 31,250-baud MIDI when its peer restarts. Fix the per-port receive watchdog and discard partial MIDI messages at a confirmed rate loss. Update the OLED to distinguish a current fault from an earlier interruption. The release replay reproduced both a working port displaying `DIN ERR` and a port reporting Turbo while its modeled peer had already returned to 1×.

**Baseline.** The local dual-port bridge at tag v1.0.3, commit `0352df6`. Both released HEX images passed the SHA-256 manifest. The paired AVR replay executes those images and inspects USB input, DIN output, UART divisors and, for the display test, the OLED pixels. A separate accelerated test exercises the production C++ link state machine. The installed version, Machinedrum mode and wire traffic from the reported incident are unknown. [v1.0.3 firmware checksums](https://github.com/waftlord/mc-turbo-midi/blob/v1.0.3/SHA256SUMS) · [Paired replay](tests/idle_reset_audit.py) · [Timer replay](tests/idle_time_audit.cpp)

## Findings that explain the symptoms

### 1. The peer can return to 1× while the bridge stays at Turbo

The ordinary Turbo watchdog measures time since **any decoded byte**. Clocks, undecodable MIDI continuations and incomplete statuses can all refresh it. Final-rate confirmation also accepts a single status other than EOX. Elektron's Machinedrum manual describes a different test for a sensing peer. It gives a TM-1 Active Sensing interval of about 150 ms and calls for normal speed when sensing has been absent for over 300 ms. [Link byte handling](src/TurboLink.cpp#L306) · [Active watchdog](src/TurboLink.cpp#L439) · [Elektron manual, Appendix C](https://www.elektron.se/wp-content/uploads/2024/09/machinedrum_manual_OS1.63.pdf#page=120)

In a reset replay, the peer sent eight isolated 1× Active Sensing bytes (`FE`) at 150 ms intervals, starting before the watchdog expired. An independent ideal 8N1 sampler produced the characters and framing flags for each receiver baud. The release HEX then processed those inputs.

| MegaCMD receiver | What the UART saw | What the host received | Queried rate after 1.12 s |
| --- | --- | --- | --- |
| Port 1 at 2× | Eight `F8` bytes with valid stop bits | Eight false MIDI clocks | 2× |
| Port 2 at 4× | Eight `80` bytes with valid stop bits | No complete MIDI event | 4× |

When the stream stopped, both ports fell back and passed the next notes in both directions. The same traffic can therefore keep recovery from starting. A reset with a genuinely quiet gap longer than the watchdog should take the ordinary fallback path first. Capturing the length of that gap and the first post-reset bytes would distinguish these cases on the user's MD. The regular paired harness supplies bytes at the current bridge rate by default, which is why its existing disconnect test misses this failure. The added sampler covers isolated FE at integer rate ratios and ideal edges. [Replay and sampler](tests/idle_reset_audit.py) · [AVR receiver sampling, sections 22.8.1–2](https://ww1.microchip.com/downloads/en/devicedoc/atmega640-1280-1281-2560-2561-datasheet-ds40002211a.pdf#page=213)

### 2. A historical framing error can keep a healthy port showing DIN ERR

At 1×, an isolated framing error before the first non-realtime status was suppressed. After a valid note, the same framing error set `DIN ERR` and triggered a 1× speed report. The bridge subsequently delivered fresh notes both ways on both ports and answered the read-only rate query. The OLED still showed `DIN ERR` on the affected port. The fault has no automatic expiry or clean-traffic acknowledgement. The link also records a failed negotiation when this happens at ordinary speed. An error indication can therefore be accurate for the lost byte and misleading about the port's current availability. [DIN error handling](src/main.cpp#L523) · [Transport error handling](src/TurboLink.cpp#L324) · [OLED label priority](src/Panel.cpp#L344)

Silence at 1× supplies no byte that could set the UART framing flag. A MIDI Stop (`FC`), System Reset (`FF`), clock (`F8`) or Active Sensing (`FE`) is a MIDI byte. A **UART framing error** is a separate hardware indication. Once the port has seen a non-realtime status below F7, the startup noise exemption stays off across idle periods and baud changes. A raw-ring overflow or hardware overrun normally selects `RX FULL`. Some framing errors during a Turbo speed change are already absorbed by the negotiation handler. After an ordinary framing fault, realtime still passed, orphan channel data was discarded, and a fresh channel status restored reception. A source that resumes with running-status data alone can appear silent until it supplies the status again. [UART interrupt](src/FastUart.S#L54) · [Parser resynchronization](src/main.cpp#L457)

### 3. A rate loss can splice two MIDI sessions together

Two release replays exposed different boundary failures. On DIN input, a peer stopped at `90 3C` during 4× operation. After a silent fallback, the first 1× data bytes `45 3D 46` generated `90 3C 45` and `90 3D 46` at USB. The half-finished note and running status survived the change. An already-visible incoming SysEx on the other port did receive its recovery EOX.

In the other direction, a host dump began at 4×. A framing fault started recovery, and the host submitted the tail while the bridge waited. At 1× the bridge transmitted the orphaned `35 36 F7` before the next complete note. For a librarian, that is a failed transfer even when the next note passes. A reopen or power cycle clears this state, which can make a restart look like the only remedy. [Rate change and UART reconfiguration](src/main.cpp#L298) · [Recovery and queued output](src/main.cpp#L638) · [Replays](tests/idle_reset_audit.py)

### 4. Upgrade mode has an intentional silent-peer exception

The confirmed Machinedrum upgrade receiver may wait silently for an OS file. Its capability reply alone is insufficient. The bridge verifies the final rate by querying it again. After a matching reply it holds Turbo during silence. A later decoded FE arms ordinary timeout behavior. If the MD exits that loader or is reset in silence, the MC has no new evidence of the mode change and can keep transmitting at the old rate. The accelerated run held a confirmed silent loader at 4× for 72 simulated hours. A physical loader session and an unplugged input can look identical during that wait. [Loader protocol and prior bench observation](PROTOCOL.md#machinedrum-midi-upgrade) · [Recovery state](src/TurboLink.cpp#L447)

### 5. A paused host can make a live Turbo peer look disconnected

In a release replay the host stopped reading USB IN, Port 1 received an 8× dump with a genuine FE about every 100 ms, and Port 2 kept sending FE at 8×. **Port 1 fell to 1× after 1,027.4 ms of traffic** while the sender was still transmitting. Its OLED showed `NO TURBO`. Port 2 held 8×. After host reads resumed and the test peer was aligned to 1×, both ports carried fresh notes. Shorter host pauses gave the different outcomes below.

With the USB packet queue full, the foreground uses changes in the raw ring's eight-bit write index as evidence that the peer is alive. When the raw ring fills, additional characters cannot advance that index. After 300 ms with no observed progress the ordinary watchdog can drop Turbo. Buffer exhaustion explains the lost portion of the dump. Continuing FE at the UART should still identify a live peer and prevent the extra baud change. [Backpressure handling](src/main.cpp#L503) · [Full-ring interrupt path](src/FastUart.S#L70)

## Other inactivity and data paths exercised

| Condition | Result on v1.0.3 |
| --- | --- |
| Ordinary idle and timer wrap | In five accelerated 72-hour schedules spanning the 32-bit millisecond wrap, quiet 1× stayed at 1×. FE sustained ordinary 4×. Clock alone and orphan data alone also held 4× after sensing stopped. A confirmed silent loader held 4×. The same link completed 1,000 negotiation/silent-loss cycles. With TX already drained, loss began at 301 ms after the last byte and 1× was selected on the next test tick. This exercises timers, separate from a physical soak. |
| One peer disappears | With Port 1 initially at 2× and Port 2 at 4×, only Port 1 fell back and Port 2's notes arrived intact. A second replay paused USB IN and disconnected one of two 8× peers. The live peer's dump and the next messages on both routes arrived intact. Missing, incompatible and simultaneous negotiations also admitted fresh ordinary MIDI. |
| Interrupted SysEx or running status | After a UART fault inside an incoming dump, the good prefix and one recovery EOX reached the host. Subsequent 873-byte and 813-byte messages were exact on the respective ports. Two faults queued before foreground service discarded a note lying between them. An open DIN dump without any UART error held a read-only query for at least 800 ms. The next new note closed the dump and released the reply. The 750 ms cleanup applies to a pending speed change. |
| Slow host send or busy USB | Host fragments 48 ms apart produced first DIN bytes at roughly 151 ms and 1,252 ms for the two tested buffering schedules. At dual 8× with a 128 ms host-IN pause, each port delivered all 24,070 USB IN and 24,068 DIN OUT bytes. A 600 ms host-IN pause with 15,000 incoming bytes per port also passed. With 20,000 bytes and an 800 ms pause, the ports retained 18,139 and 18,142 payload-prefix bytes and emitted a recovery EOX. Both passed the next fresh message. |
| USB halt, suspend and reconnect | Both endpoint directions resumed after a temporary halt. A 450 ms test holding the USB suspend flag buffered a note and delivered it after release. USB bus reset, configuration reselection, address change, a bad internal CRC and invalid credits recovered fresh traffic on both ports. Actual OS sleep, endpoint rebinding and USB bus electrical behavior need physical testing. |
| Transmitter never reports drained | Holding the TX-drain callback false for ten simulated minutes left the port in recovery at the old rate even after a 1× request. Releasing it restored 1× immediately. This was an injected state-machine condition. The release replays with modeled working UART hardware drained normally. |

[Negotiation replay](tests/negotiation_fault_replay.py) · [UART fault replay](tests/din_rx_fault_replay.py) · [USB transport tests](tests/usb_transport_replay.py) · [USB reconfiguration](tests/usb_reconfiguration.py)

**Host data that changes the mode.** A librarian reopening a port can send a TM-1-compatible discovery request. At 1× with a higher cap, that request can initiate a new negotiation. The private status query in the recovery instructions only reads the settled rate. A distinct exact host control selects the serial updater, which has its own `USB UPDATE` screen. When investigating an idle-to-active transition, capture the host's first outbound messages as well as the MD's. [Host control dispatch](src/main.cpp#L409)

## Update plan

1. **Restore ordinary 1× service on the affected port first.** On a peer that has demonstrated Active Sensing, track the last received FE independently of generic byte activity. Ensure the receiver can still account for FE during USB backpressure. Exercise clock-only, orphan data, dense musical traffic and SysEx with interleaved FE. Once the peer-loss deadline is reached, stop Turbo keepalives, drain or bound the old-rate transmission, return to 1×, then accept the first fresh status. Leave renewed Turbo negotiation to an explicit request. Real clocks and misread FE can be indistinguishable before the deadline. Capture that transition and avoid suppressing valid clock throughout a set.
2. **Reset MIDI state at the same port boundary.** Clear the DIN control prefix, packetizer, partial channel message and running status. End any already-delivered incoming SysEx once. Discard outgoing continuation data belonging to the interrupted transfer and preserve independently framed subsequent messages. Reconcile byte credits for anything discarded. Keep the USB session, the other port and its clock running. Qualify the quiet guard and TX-drain deadline with a full UART queue.
3. **Make the panel describe current service.** Treat a single 1× framing fault as a receive discontinuity. Show a brief warning, recover on a fresh complete message, and return to `READY` at 1×. Keep repeated errors visible while they continue. Track the last fallback reason and counters per port so a bench capture can distinguish framing, overrun, ring full, peer silence and USB reset. Avoid injecting a new speed report for every isolated fault when the settled rate has stayed at 1×.
4. **Preserve the loader's silent wait.** Keep its final-rate confirmation and preserve long legitimate pauses before and during an upgrade. Provide an explicit per-port exit to 1×. Qualify an automatic exit only on a verified completion, reset or safe idle-boundary exchange that the physical loader supports. Avoid discovery traffic inside an OS transfer. A long idle timer alone cannot resolve this case.
5. **Qualify the candidate against the user's setup and a TM-1.** Capture the MD DIN output independently of the MC, record both OLED columns and time-stamp both host endpoints. Repeat at 1×, 2×, 4× and supported 8×, swapping ports and cables. Cover normal MD reset, loader exit, one-way cable loss/reconnect, clock stop/start, FE-only and output-only periods, long SysEx gaps, full buffers, client close/reopen and host sleep. Keep the second port running clock and numbered messages. Run an overnight hardware soak plus a repeated-reset run. Compare the TM-1 on the same MD, cables, host and script.

**Proposed release criteria.** Ordinary 1× stays immediately usable after a quiet period. For an ordinary sensing peer that falls back, target usable 1× within 700 ms of the last genuine FE under the qualified DIN/USB loads. Measure both the selected wire rate and the first fresh bidirectional messages. A still-sensing peer whose dump overflows the receive buffers must retain its negotiated speed, report the lost data and admit the next complete transfer. Require no spliced notes or orphan SysEx tails, exact subsequent notes and checksummed dumps, zero resets of the surviving port, and a panel that returns to `READY` after recovery. Require a silent loader to retain its rate through an extended wait and transfer. The release threshold and hardware soak are proposed checks for the update.

## Recovery on v1.0.3

Between transfers, send `F0 00 20 3C 04 00 03 01 F7` to the **affected MegaCMD USB output** to force a 1× cap. The tested 4× port returned to 1× while the other port stayed at 2× and passed all five clocks. Send a fresh note with an explicit status or start a new dump from its beginning. With the panel, one press of PAGE (Port 1) or SHIFT (Port 2) turns off a currently active Turbo link. The read-only query `F0 7D 4D 43 4C 01 01 F7` reports the bridge's settled rate. An independently captured note or known dump verifies the physical DIN path. [Port controls](PROTOCOL.md#per-port-control)

## Run the recovery regressions

The measurements above are the historical v1.0.3 baseline. The current replays assert v1.0.4 recovery, including TM-1 activity semantics and quiet fallback after peer loss. From the dual-bridge checkout, run the following with Python 3.10+, AVR binutils and a host C++ compiler. [Candidate testing instructions](TEST_FIRMWARE.md)

```sh
shasum -a 256 -c SHA256SUMS
python3 -B tests/idle_reset_audit.py
c++ -O2 -std=c++11 -Wall -Wextra -Werror -pedantic -Isrc tests/idle_time_audit.cpp src/TurboLink.cpp -o /tmp/mc-idle-time-audit
/tmp/mc-idle-time-audit
```
