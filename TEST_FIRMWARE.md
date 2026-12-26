# MegaCommand DIY dual bridge v1.1.0 verification and rollback

This checklist covers the two USB MIDI pairs, saved local Thru routes and independent Turbo links up to 8×. [Release notes](RELEASE_NOTES.md) · [Protocol](PROTOCOL.md) · [Software tests](tests/README.md)

## Install or update

1. Stop playback and transfers. Extract the [v1.1.0 release ZIP](https://github.com/waftlord/mc-turbo-midi/releases/tag/v1.1.0). From its root run `shasum -a 256 -c SHA256SUMS` on macOS or `sha256sum -c SHA256SUMS` on Linux. Both images should report **OK**. The [installation guide](README.md#install-on-megacommand-diy) covers Windows, fresh installations and hardware DFU.
2. A matched v1.0.2, v1.0.3 or v1.0.4 bridge already has the correct ATmega16U2 USB image, SHA-256 `85941b0d4a84c804a2166eabf48617e059c6cfed9650e85a22aaa72806ef10df`. Update only the ATmega2560 on these boards. For full MCL, v1.0.0, v1.0.1 or an unknown pair, follow the guide for both chips.
3. On a dual bridge, hold **PAGE** during power-on and release it at **USB UPDATE**. Alternatively send `F0 7D 4D 43 4C 01 03 F7` once to **MegaCMD Port 1** over USB MIDI. Use the **MegaCommand DIY** profile in [MCL Hex Flasher](https://wftlrd.uk/mclhexflasher/) or AVRDUDE with Wiring/STK500v2 at 115200 baud to flash `build/megacommand-diy-dual-atmega2560-update.hex`.
4. Restart with PAGE released. Look for **1.1.0** on the splash and both **MegaCMD Port 1** and **Port 2** as inputs and outputs. Check the displayed Thru settings before playing. PAGE-held startup bypasses saved routes and preserves them for the next normal boot.

### Verify the application

Send each read-only query to one USB MIDI output at a time. Expect the reply on its matching input. Neither query starts Turbo.

| Send | Expected reply |
| --- | --- |
| `F0 7D 4D 43 4C 01 04 F7` | An 18-byte message beginning `F0 7D 4D 43 4C 01 05 01 01 00 00` identifies stable v1.1.0. |
| `F0 7D 4D 43 4C 01 01 F7` | Before negotiation, `F0 00 20 3C 04 00 02 01 F7` reports 1×. |

Verify each physical DIN path separately with a known message or a saved dump. Record both rates, active routes, OLED warnings and the full [diagnostic reply](PROTOCOL.md#per-port-control) if a problem repeats.

## Check local Thru

Connect Machinedrum IN and OUT to P1 and Monomachine IN and OUT to P2. Disable DAW echo and competing clock sends. Start with playback stopped. Tap **A** to inspect both rows. Tap A again to select the other direction. **B** toggles SYNC, **C** toggles NOTE and **D** toggles CC for the highlighted row. The display returns to the speed view after eight seconds.

| Check | Expected result |
| --- | --- |
| Set the Machinedrum to internal tempo with Tempo Out and Ctrl Out on. On the Monomachine select external Tempo Sync and accept Transport. Enable SYNC on **1 TO 2** and start the Machinedrum. | The Monomachine follows tempo and transport. Selecting the route alone never starts playback. |
| On **2 TO 1**, enable NOTE and CC. Send a mapped note, its release and a controller change from a Monomachine MIDI track. | The Machinedrum responds on the selected channel. With only these routes enabled the summaries read **TO 2 S** and **TO 1 NC**. |
| Stop playback. Reverse the instruments' clock and transport settings. Enable SYNC on **2 TO 1**. | Only the new direction sends sync. NOTE and CC choices stay unchanged. The Machinedrum follows the Monomachine. |
| Stop playback, let negotiation finish, wait about 100 ms after editing, then power-cycle the bridge. | Both rows return, including without a USB host. Both ports start at 1×. The bridge replays no notes, pedals or transport. |
| Hold **A** for one second from either screen. Wait about 100 ms after clearing and power-cycle again. | Both routes stay off. The hold schedules tracked note and pedal releases. It sends no Stop. |

Only the Thru switches save automatically. **SAVE** and **LOAD** cycle Turbo limits. Interrupting a save can restore the previous configuration. With no valid record both rows start off. See [routing filters and saved settings](PROTOCOL.md#local-din-thru).

## Recovery checks

- **THRU ERR** can mean local messages were dropped. Stop playback, reduce traffic, check cables and clear the routes before trying again. Silence a disconnected receiver locally.
- **Stalled host dump** can delay releases. Cancel the sender, wait at least 750 ms after the last payload, then hold A for one second. If the first hold came too early, release A, wait and repeat even with routes off. An eligible output sends one end-of-SysEx byte before its pending releases. A paused transfer can be cut short. [Recovery conditions](PROTOCOL.md#congestion-and-interrupted-dumps)
- **USB reset** preserves Thru selections. Reopen both pairs after enumeration, repeat the queries and restart interrupted dumps from the beginning. Verify each length and checksum.
- **Turbo and peer loss** can be checked with Thru off. Enable Turbo using PAGE or SHIFT. The rate should hold through idle with a sensing peer. Power off one instrument. Its port should return quietly to 1× while the other retains its rate. After restart re-enable Turbo explicitly. To force 1× between transfers send `F0 00 20 3C 04 00 03 01 F7`. [Link behavior](PROTOCOL.md#link-stability-and-peer-loss) · [TM-1 reference](TM1_REFERENCE.md)
- **OS upgrades** require uninterrupted transfers. Clear Thru before entering the [Machinedrum MIDI UPGRADE screen](PROTOCOL.md#machinedrum-midi-upgrade). Avoid holding A during an upgrade. Negotiation can be tested without sending an OS file.

## Rollback

To keep routes off on a future reinstall, hold A for one second on v1.1.0, let any negotiation finish and wait about 100 ms before rolling back. Earlier stable applications ignore saved Thru settings. A flash-only upload leaves the EEPROM records intact.

Use the same PAGE-held procedure with the [v1.0.4 application](https://github.com/waftlord/mc-turbo-midi/releases/tag/v1.0.4) and its own manifest. The 2560 HEX SHA-256 is `ac16f78ee913ebbb1037df114cc9ac48d1e22fc56b9e30f81d71f9da6ce9bdb8`. Keep the same 16U2 image. The splash should read **1.0.4**. The [release archive](README.md#release-archive) also includes [v1.0.3](https://github.com/waftlord/mc-turbo-midi/releases/tag/v1.0.3) and earlier versions.
