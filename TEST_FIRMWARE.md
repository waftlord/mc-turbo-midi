# MegaCMD DIY Dual MIDI v1.0.4-rc.1

Test firmware for a MegaCMD that stops receiving MIDI after a Machinedrum reset, or continues to show a DIN fault after traffic resumes. The change is in the ATmega2560 application. The matched ATmega16U2 USB image has SHA-256 `85941b0d4a84c804a2166eabf48617e059c6cfed9650e85a22aaa72806ef10df`, shared with v1.0.2 and v1.0.3.

**Verified in simulation.** The compiled pair returned both 2× and 4× ports to 1× within 320 ms in the wrong-baud sensing replay. An 8× framing-error case returned within 400 ms while the other port delivered every note. During a 1.55-second USB IN pause, the overloaded port reported RX FULL, retained 8× and delivered the next fresh notes. The native link simulation passed 1,000 negotiation/loss cycles and 72-hour schedules crossing timer wrap. The simulated PAGE upload from the v1.0.3 pair returned to both MIDI endpoints. Physical MD reset timing and overnight use are the remaining bench checks for this candidate.

**Verified on a MegaCMD DIY.** The remote update command switched the board from USB MIDI to serial. AVRDUDE wrote and verified all 25,634 ATmega2560 application bytes by read-back. The board returned to USB MIDI automatically. Both ports reported v1.0.4-rc.1 with zero diagnostic counters after boot. Port 1 reported 4× and Port 2 reported 1×.

**Timing tradeoff.** With two long 8× dumps in each direction and a 128 ms host-read pause, the first DIN bytes took 1.038/1.040 seconds on Ports 1/2, versus 0.930/0.932 seconds on v1.0.3. Each port delivered all 24,068 outgoing and 24,070 incoming bytes. The longest gaps within the dumps decreased from 1.861/1.860 ms to 1.832/1.728 ms. In the separate 1× interrupted-dump test the first complete new note took 2.29/2.25 ms, versus 2.28/2.30 ms on v1.0.3. [v1.0.3 stress profile](tests/measurements/v1.0.3-idle-audit-stress.json) · [Candidate stress profile](tests/measurements/v1.0.4-rc.1-stress.json)

## Flash an existing v1.0.2 or v1.0.3 dual bridge

1. Finish any transfer. Extract the ZIP. From the folder containing `SHA256SUMS`, run `shasum -a 256 -c SHA256SUMS` on macOS or `sha256sum -c SHA256SUMS` on Linux. Both entries should say `OK`.
2. With the bridge running, send `F0 7D 4D 43 4C 01 03 F7` once to **MegaCMD Port 1** over USB MIDI. The board switches to serial update mode. You can also enter this mode by holding **PAGE** while powering up and releasing it when **USB UPDATE** appears.
3. In desktop Chrome or Edge, open the MCL Hex Flasher, select **MegaCommand DIY**, select its USB serial port, and choose **`build/megacommand-diy-dual-atmega2560-update.hex`** from the candidate package. Flash and wait for success. For a read-back verified serial upload use the AVRDUDE command in the installation guide. [MCL Hex Flasher](https://wftlrd.uk/mclhexflasher/) · [Serial upload and other installed versions](README.md#install-on-megacommand-diy)
4. With PAGE released, the application restarts. Look for **1.0.4 RC1** on the splash and **MegaCMD Port 1** and **MegaCMD Port 2** in your MIDI application. The private diagnostics query below also identifies the running version.

## Test with the Machinedrum

| Action | Expected result |
| --- | --- |
| At 1×, send a note or a known dump in each direction, leave the connection idle, then repeat. | The first complete new message passes. After a transient framing fault, the panel returns to READY on clean input or after two quiet seconds. |
| Start regular MD Turbo and keep clock or numbered notes running on the other port. Restart the MD while leaving the MegaCMD powered. | If the MD loses the negotiated rate after sending Active Sensing, the affected port returns to 1×. Once the MD has booted, a fresh note and a new complete dump pass both ways. The other port keeps its rate. Repeat with the ports exchanged. |
| Stop a dump by resetting the peer, then start a new one. | Discard the interrupted dump. Check the new dump's length and contents. A tail from the old outgoing dump and a note assembled across the rate change should never appear. |
| Use the MD's MIDI UPGRADE ready screen and leave it waiting. | A confirmed silent loader keeps its negotiated rate. Turn Turbo off with PAGE for Port 1 or SHIFT for Port 2 when leaving the loader, before returning to ordinary MIDI. The handshake can be checked without sending an OS file. |

The candidate bounds how long a previously sensing port can stay at a stale rate. A 1× sensing byte can still look like a clock at 2× before the 300 ms detection window expires. A host that stops reading long enough to fill the DIN buffers can lose the current dump. The port can retain Turbo while genuine sensing or an ongoing dump continues at the wire.

**Read diagnostics** on the affected USB output with `F0 7D 4D 43 4C 01 04 F7`. A reply beginning `F0 7D 4D 43 4C 01 05 01 00 04 01` identifies this build. Save the full reply and note which port, rate and MD mode you used if a failure repeats. To force ordinary MIDI on just that port between transfers, send `F0 00 20 3C 04 00 03 01 F7`. [Diagnostic fields](PROTOCOL.md#per-port-control)

**Rollback** on the matched dual USB bridge by repeating the PAGE procedure and selecting the v1.0.3 ATmega2560 image. Its release SHA-256 is `01694e68eb0779b9af6389ed8d4cfd850f5efaba041bf81d2ecee57755efb0b1`. [v1.0.3 release](https://github.com/waftlord/mc-turbo-midi/releases/tag/v1.0.3)
