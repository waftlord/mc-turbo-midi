# Dual-Turbo bridge interface

## Connect any host or DIN peer

Each MIDI pair on the host corresponds to one physical DIN IN/OUT pair. Select the input and output for the same cable. Port 1 and Port 2 have no fixed instrument roles in firmware. A native app, browser with Web MIDI SysEx access, DAW, or librarian can use either pair. A host application can implement its own routing, clock, editor, librarian or controller on top.

The bridge passes channel voice, system common, realtime, and manufacturer SysEx through the selected port. It does not interpret Elektron kits, patterns, songs, or extension data. The bridge reserves the specific control frames below and manages Turbo keepalive on DIN. Realtime messages can occur during SysEx and should be handled separately by a byte-stream parser. Each DIN port starts at standard MIDI speed, 31.25 kbaud. A peer that implements compatible Elektron TurboMIDI can negotiate a faster common wire rate over a paired IN and OUT connection. Stock firmware and custom firmware use the same byte path. A particular firmware's Turbo rate and SysEx behavior must be confirmed on that build.

## Local DIN Thru

Since v1.1.0 the ATmega2560 can also copy selected DIN input messages directly to the opposite DIN output. Thru works without a USB host. Each USB input still receives its own DIN traffic. The two DIN links negotiate independently up to 8×. Their rates can differ.

Tap encoder **A** to open Thru, then tap it again to switch between **1 TO 2** and **2 TO 1**. The first number is the source. The highlighted row determines which direction the other pushes edit.

| Push | Column | Messages sent to the opposite DIN |
| --- | --- | --- |
| **B** | SYNC | Clock `F8`, Start `FA`, Continue `FB` and Stop `FC` together. Selecting one source disables the other. Tap the active source again for off. |
| **C** | NOTE | Note On `9n`, including velocity zero, and Note Off `8n`. |
| **D** | CC | Control Change `Bn`, controller numbers 0–119. |

NOTE and CC are independent in each direction. Channels and values pass unchanged. Other messages, including Song Position Pointer, channel-mode CCs, program changes, SysEx, Turbo negotiation and Active Sensing, stay off the cross-port route. Sync follows incoming messages and does not generate missing ticks, align song positions or start playback on selection.

**Only one clock source should drive the follower.** Local SYNC suppresses USB Clock, Start, Continue and Stop to that output. Turn SYNC off for DAW control. Disable external MIDI echo and avoid sharing the same channel and key between host and routed notes. The bridge leaves instrument settings unchanged. [Two-machine verification](TEST_FIRMWARE.md#check-local-thru)

### Saved settings and reset

Both rows save automatically in the last 64 bytes of ATmega2560 EEPROM. Allow about 100 ms after the final edit and let Turbo negotiation finish before removing power. A power cut during a write can restore the preceding complete configuration. A normal boot loads the newest valid record or starts with both rows off. Rates restart at 1×. No notes, pedal state or transport events replay. Holding PAGE at startup enters USB UPDATE with routes inactive and saved settings intact.

Hold **A** for one second from either screen to turn both rows off, save OFF and schedule releases for tracked keys and pedals. This sends no transport Stop. CC64, CC66 and CC69 at values of 64 or above count as held pedals. Cleanup can send zero for those controllers, so check custom mappings.

### Congestion and interrupted dumps

Sync has priority and can interrupt a SysEx message. Notes and CC wait for a complete message boundary. The bridge restores running status when needed. If a local queue stalls for 24 ms the bridge drops stale events and schedules releases. **THRU ERR** indicates a routing interruption or overload. A fast source can overrun a slow destination, even for clock ticks. Reduce traffic and check both instruments. Thru pauses during Turbo negotiation, recovery and a recognized silent upgrade session.

A USB reset leaves the route selections in place. An unfinished host SysEx on a DIN output can still delay local releases until the dump ends or USB recovers. **To abandon a stalled dump**, stop playback and cancel the sender. Wait at least 750 ms after its last payload, then hold **A** for one second. For each settled output with pending releases, an open host dump, empty transmit queue, no pending control prefix and idle transmitter, the bridge sends one `F7` before releasing pedals and notes. It discards late continuations until a new status arrives.

The check runs once per hold. If the sender was still active, release A, wait for silence and hold again, even if both rows already show OFF. A genuinely paused dump can be cut short. Restart interrupted transfers from the beginning and verify their contents. Clear routes before an OS upgrade and avoid the hold during the upgrade.

## Per-port control

Send these messages on the USB MIDI destination paired with the DIN port being controlled. Replies come back on that port's USB MIDI source. Ordinary MIDI applications can use the negotiated port without issuing any of these commands.

| Direction | Bytes | Meaning |
| --- | --- | --- |
| Host → bridge | `F0 00 20 3C 04 00 01 F7` | TM-1-compatible read-only rate query. It never starts negotiation. Use the set-rate command or the panel to enable Turbo. |
| Host → bridge | `F0 7D 4D 43 4C 01 01 F7` | Read the settled DIN rate without starting Turbo. |
| Host → bridge | `F0 7D 4D 43 4C 01 04 F7` | Read the firmware version and diagnostics on this port. |
| Bridge → host | `F0 7D 4D 43 4C 01 05 01 01 00 00 ss rr ff oo qq uu F7` | v1.1.0 stable, settled rate, last reason for leaving active Turbo, and four counters. |
| Host → bridge | `F0 00 20 3C 04 00 03 ss F7` | Set the rate limit and initiate negotiation where applicable. |
| Bridge → host | `F0 00 20 3C 04 00 02 ss F7` | The settled rate, after a query, reconnect or rate change. Turbo confirmation requires a status byte received from the peer at the final baud rate. A batch containing data bytes alone cannot confirm the link. |

Use limit code `01` or legacy `00` for 1×, `02` for 2×, `04` for 4× or `07` for 8×. A 1× cap keeps the port at standard MIDI speed until the cap changes or the panel starts Turbo. The result may be below the cap. When the bridge initiates and an attempted Turbo rate fails its test or lacks final-rate confirmation, it can retry at a lower rate. If negotiation fails or an active link is lost, the affected port returns to 1×. Reapplying a cap above the current rate asks that port to negotiate again. The rate is the DIN wire rate. The two ports share a USB transport, so their concurrent sustained throughput can be lower.

Change speeds between transfers with one initiator per DIN pair. A simultaneous attempt can time out and settle at 1×. Retry from one end once both peers are idle. Speed replies are asynchronous, carry no request ID, and may wait for a MIDI message boundary. Treat an absent report as unknown. On disconnect, invalidate in-flight requests and the displayed rate. On reconnect, rebind both endpoints and query again. The live DIN link may have kept its previous rate. Retry interrupted instrument transfers at the application level.

For stock equipment or an unknown model, begin at 1× or use a conservative 4× cap during qualification. Raise the cap only after the peer is stable. For unidirectional connections, use 1×. Active Sensing used for Turbo is link-local. The bridge also consumes exact DIN TurboMIDI handshake frames and a host-side USB recovery command. These reserved frames are not a general-purpose tunnel.

The version bytes encode major, minor, patch and release-candidate number. Stable v1.1.0 reports `01 01 00 00`. The last byte is zero on stable releases. The ATmega16U2 USB image is unchanged from v1.0.2 through v1.0.4. The diagnostics identify the ATmega2560 application. Thru settings and warnings appear on the panel only.

The diagnostic reason `rr` is 0 until an active Turbo link has been left, 1 for a peer timeout, 2 for a UART fault and 3 for a requested rate change. Counters are observed framing/parity fault groups (`ff`), hardware overrun groups (`oo`), software receive-buffer exhaustion groups (`qq`) and established USB transport session resets (`uu`). Each saturates at 127 and resets on power-up. Several errors can coalesce before the main loop sees them. Reading diagnostics preserves the counters and waits for an input message boundary.

Once a peer has supplied Active Sensing at Turbo, fresh clean DIN bytes refresh the receive watchdog at the UART, including FE, MIDI Clock, channel messages, system-common messages and SysEx. This matches the TM-1's permissive receive-activity policy. Stale bytes being drained from a queue do not refresh that wire timestamp. The UART records new activity even if its receive ring is full. A UART framing fault at 1× displays a warning until a complete message arrives or two seconds pass without another reported framing fault.

### Link stability and peer loss

Ordinary idle uses periodic Active Sensing to maintain the negotiated rate. If the instrument is powered off or the wire goes quiet, the bridge recovers at 1× and stays quiet. After the MD boots, use PAGE/SHIFT or an explicit host rate request to enable Turbo again. Reading either rate query does not change that state.

A framing or parity fault abandons the damaged input message and holds outgoing payload. Keepalives continue. Clean incoming messages can restore service at the same rate. Without fresh evidence for 400 ms the port returns to 1×. This allowance follows the [original firmware's receive-watchdog timing](TM1_REFERENCE.md) and tolerates a missed 150 ms sensing byte plus jitter. Negotiation confirmation has its own 300 ms deadline. Repeated faults do not restart the peer-loss deadline. Explicit transitions that must let the other end expire use a 450 ms quiet guard.

A 1× sensing byte received at 2× can look like a valid MIDI Clock. A continuous stream of valid-looking bytes can retain the old rate until a quiet gap or an explicit recovery request. A normal MD power-off supplies that gap.

### Machinedrum MIDI UPGRADE

Enter **READY TO RECEIVE MIDI UPGRADE** with both DIN cables connected. Press **PAGE** for Port 1 or **SHIFT** for Port 2 and wait for **TURBO** before sending the OS file. If a previous negotiation left the devices at different rates, return the bridge to 1× and re-enter MIDI UPGRADE on the Machinedrum before retrying.

The stock 1.63 startup receiver answers the DIN speed request (`10`) with `11 7F 00 00 00` after the Elektron header. It advertises no certified speeds but accepts both tests at the proposed transfer rate. With the default maximum, the bridge tries 8×, then 4×, then 2× as needed. A user-selected lower cap limits the first attempt. The receiver must return the test pattern and second test result (`17`). If a peer with the same capabilities declines an equal-rate proposal, the bridge retries it with a faster test rate. The TM-1 v1.05 button handshake also uses `10` and selects its final rate after `17`. [Elektron TM-1 firmware](https://www.elektron.se/support-downloads/accessories)

If that capability reply is followed by silence, the bridge repeats `10` at the final rate. A matching complete reply releases queued data and allows the port to stay at Turbo while the receiver is silent. A peer sending Active Sensing uses the ordinary timeout. After the upgrade, turn Turbo off on the bridge before reconnecting or returning to normal operation. A silent receiver and a disconnected cable look alike. Turning Turbo off sends `12 01 01` at the negotiated rate and returns the bridge to 1×.

On the physical Port 1 upgrade-mode check, the receiver acknowledged the 8× proposal but gave no first test result at that speed. It returned both test results at 4× and answered discovery again at 4×. The regular application subsequently negotiated and held 4× under the maximum cap. This check exercised negotiation through the ready screen. The OS file was not sent.

## Web MIDI examples

[The passive capture example](examples/passive-capture.html) listens to either or both MIDI inputs and saves raw SysEx without sending MIDI. For applications that control bridge speed, [the Web MIDI adapter](examples/web-midi.mjs) takes a paired input and output obtained with `navigator.requestMIDIAccess({sysex: true})` in a secure context. Call `querySpeed()` or `setLimit(4)` as needed and receive ordinary messages through `onMidi`. Other MIDI backends can send and parse the same bytes.

## Transfer behavior

If a pending speed change is blocked by an incomplete MIDI message, the bridge abandons the incomplete message after 750 ms without payload and once buffered bytes have drained. Realtime clock and Active Sensing do not extend the wait. A USB transport reset discards queued traffic, so a librarian must restart any interrupted transfer. DIN cannot slow an upstream sender when host reads stall long enough to exhaust the receive buffers.

The control filter briefly buffers prefixes that could address the bridge. If the prefix turns out to be ordinary SysEx, up to four interleaved realtime messages retain their byte positions through this filter. While the foreground is servicing the stream, a two-millisecond deadline or a fifth realtime byte releases the waiting realtime messages even if the prefix remains ambiguous. The filter can still recognize the eventual control. This bounds the delay on a clock when the sender stops mid-header. On DIN input, USB-MIDI emits SysEx in groups of three bytes. A realtime event arriving inside an incomplete group can reach USB before that group. A realtime event following a completed same-cable SysEx group still starts a fresh USB IN bank.

On a DIN UART fault in a SysEx that has already reached USB, the bridge emits any remaining buffered bytes from before the fault together with a recovery F7. A receiver must validate payload lengths and content before treating the transfer as complete. If several UART errors arrive before the foreground reaches the first error, the raw DIN ring marks one lost interval from the first error through the last. A complete message within that interval is discarded. The next valid status after the last error resumes parsing. A recognized DIN Turbo control also ends any preceding channel running status.

### USB buffering and recovery

Each DIN pair has its own input ring, packetizer and output byte queue. The two pairs share the internal 1 Mbit/s UART and the USB endpoints. The sender escapes the internal frame markers, attaches a CRC-8 and observes per-port byte credits and shared bank credits. The receiver checks the CRC before making a bank visible. An internal framing error, invalid grant, USB bus reset or a host selecting the USB configuration again can discard in-flight traffic on both cables. Wait for enumeration and a read-only speed reply on each pair, then resend the interrupted message from its start.

For host-to-DIN SysEx, the bridge can prefill an open message to reduce gaps during concurrent dumps. It releases a complete record immediately when its turn reaches the head of the queue. It also releases the pending start when a subsequent channel status ends the record. For an open record the prefill ends at 7,168 bytes, after 150 ms without new payload, or after 1,250 ms from its start. After 150 ms it also releases a queue that accumulated fewer than one byte per elapsed millisecond. These are limits on deliberate buffering. Queued earlier MIDI, negotiation, the DIN serialization time and USB scheduling add to the time a host observes.

During a host IN pause, the main MCU can keep receiving into external SRAM. The UART interrupt records clean wire activity before checking space in the raw ring. A full ring can lose part of the message while a live sensing peer retains its negotiated rate. A received F7 after a fault can be a recovery terminator. Verify the expected length and contents before accepting a dump.
