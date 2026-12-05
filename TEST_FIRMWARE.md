# MegaCMD DIY Dual MIDI v1.0.4 verification and rollback

v1.0.4 is the stable release of the RC3 Turbo stability changes. A recoverable receive fault holds outgoing payload while fresh clean wire activity restores service at the same baud. Clock, channel messages, system messages, SysEx and Active Sensing all sustain a live link. The 400 ms receive watchdog permits one missed 150 ms sensing byte plus jitter. Repeated faults do not extend the deadline.

After real peer loss the affected port returns quietly to 1×. Re-enable Turbo with PAGE/SHIFT or an explicit host rate request after the MD boots. Both rate queries are read-only. The RC2 candidate's perpetual reconnect loop is absent. [Release notes and verification](RELEASE_NOTES.md) · [TM-1 reference analysis](TM1_REFERENCE.md)

## Install or update

1. Download the complete v1.0.4 installation ZIP and extract it. From its root, run `shasum -a 256 -c SHA256SUMS` on macOS or `sha256sum -c SHA256SUMS` on Linux. Both images should say **OK**. For Windows and fresh installations, follow the [installation guide](README.md#install-on-megacommand-diy).
2. On a matched v1.0.2, v1.0.3 or v1.0.4 candidate bridge with USB image `85941b0d…`, update only the ATmega2560 application. Send `F0 7D 4D 43 4C 01 03 F7` once to **MegaCMD Port 1** over USB MIDI, or hold PAGE during power-on and release it when **USB UPDATE** appears.
3. Flash `build/megacommand-diy-dual-atmega2560-update.hex` using the **MegaCommand DIY** profile in [MCL Hex Flasher](https://wftlrd.uk/mclhexflasher/), or AVRDUDE's **Wiring/STK500v2 at 115200 baud** as documented in the installation guide.
4. With PAGE released, the application restarts into USB MIDI. The splash reads **1.0.4**. Select **MegaCMD Port 1** and **Port 2** in the MIDI client. If upgrading from full MCL or v1.0.0/v1.0.1, also follow the guide's hardware DFU step for the matching 16U2 image.

## Test with the Machinedrum

| Action | Expected result |
| --- | --- |
| At 1×, exchange notes or a known dump, leave the connection idle, then repeat. | Fresh complete messages pass. A transient DIN warning clears on clean input or after two seconds without another framing fault. |
| Enable Turbo, then leave the connected MD idle. | The settled rate remains through periodic Active Sensing. Clock and other clean incoming MIDI also maintain liveness. |
| Restart the MD while leaving the MegaCMD powered; keep traffic on the other port. | A quiet gap returns the affected port to 1×. After the MD boots, PAGE/SHIFT or a host rate request enables Turbo again. The other port retains its rate. |
| Leave the MD off for several minutes. | The bridge stays at 1× without repeated LINKING attempts. |
| Inject an isolated receive fault in the bench fixture, then supply clean input. | The fault is recorded; clean incoming messages pass and held outgoing payload resumes at the same rate. Continued silence or corrupt input eventually returns the port to 1×. |
| Interrupt a dump by resetting the peer, then start a new one. | Discard the interrupted dump. Verify the new dump's length and checksum; no partial note or orphaned SysEx tail crosses the baud change. |
| Enter the MD's MIDI UPGRADE ready screen and negotiate Turbo. | A confirmed silent loader keeps its rate while waiting. Turn Turbo off before returning to ordinary MIDI. Negotiation can be checked without sending an OS file. |

As on the TM-1, a wrong-baud byte can resemble valid MIDI Clock. Continuous valid-looking aliases can retain a stale rate until a quiet gap or explicit recovery. An ordinary power-off supplies that quiet gap. A long host-read pause can exhaust buffers and lose the current dump even while fresh wire activity keeps Turbo established.

**Diagnostics:** send `F0 7D 4D 43 4C 01 04 F7` to the affected USB output. A reply beginning `F0 7D 4D 43 4C 01 05 01 00 04 00` identifies stable v1.0.4. Record the full reply, port, rate and MD mode if a failure repeats. To force 1× between transfers, send `F0 00 20 3C 04 00 03 01 F7`. [Diagnostic fields](PROTOCOL.md#per-port-control)

## Rollback

The [release archive](README.md#release-archive) preserves the original firmware, tags and checksums. On a matched v1.0.2-or-newer USB bridge, repeat the serial update procedure with the previous application's 2560 HEX. The v1.0.3 application SHA-256 is `01694e68eb0779b9af6389ed8d4cfd850f5efaba041bf81d2ecee57755efb0b1`. Its 16U2 image is identical to v1.0.4. [v1.0.3 downloads](https://github.com/waftlord/mc-turbo-midi/releases/tag/v1.0.3)
