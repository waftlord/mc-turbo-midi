# TM-1 v1.05 reference analysis

The original firmware was inspected to guide the v1.0.4 live-link policy. The notes below distinguish static findings from timing deductions and physical testing.

```text
TM-1 v1.05 behaviour check against MegaCMD RC2

Primary reference: Elektron official TM-1 1.05 ZIP, downloaded read-only from
https://elektron.se/wp-content/uploads/2024/09/Elektron_TM-1_1.05.zip
ZIP SHA-256: 120a0edfc94a22c3ac2c108e6181e42c44ccf87c2f9b369e87a63ace0569ff9d
Decoded program SHA-256: cd4184e35b093c4f57709715d4ec994c618ac32adf4c8c58429a0c5c7df08ab2
Decoded program: 11,776 bytes from 368 official SysEx records.
The downloaded image is reference material only; it has not been altered or flashed.

Documented behaviour:
The TM-1 user guide describes enabling Turbo with its button or the C6 checkbox.
The Machinedrum TurboMIDI protocol describes Active Sensing about every 150 ms,
and returning to normal speed after loss of sensing for more than 300 ms.
Documentation does not describe perpetual background reconnection.

Static firmware control-flow findings (byte offsets in decoded image):
- 0x0772: negotiate a requested rate. 0x0874..0x0a50 evaluates candidate speeds,
  decreases failed candidates, and returns from the negotiation routine.
- Calls into 0x0772 occur at 0x114c (host control dispatch) and 0x129a
  (debounced physical button). No periodic reconnect caller was found.
- 0x1312..0x134c: peer-loss watchdog. After its receive timeout it sets rate 1
  through 0x036c, clears sensing state and schedules a rate report. It does not
  jump back to the negotiation routine.
- 0x12de..0x1310: enqueue Active Sensing while running above ordinary MIDI speed.
- 0x137c..0x13ba: once sensing has been observed, arriving DIN bytes refresh the
  receive watchdog. Generic activity is more permissive than RC1/RC2's FE or
  advancing-SysEx-only watchdog for a sensing peer.
- The receive ISR does not turn every isolated UART framing error into a new
  baud transition. The transmitter contains receive-overrun recovery separately.

Interpretation:
TM-1 attempts are bounded within an explicitly requested negotiation. After
peer loss it returns quietly to 1x and waits for a new button/host request.
Normal idle should retain Turbo through the link's periodic Active Sensing.
Absence of a reply does not establish that a powered-off peer only supports 1x.
RC2's remembered-enable, repeated two-second discovery loop is a MegaCMD
extension, not verified original TM-1 behaviour.

Limits:
This is static analysis, not a PIC18 hardware replay or an original TM-1 bench
measurement. The disassembler required correction of PIC18 relative branches
and CALL address units; extended stack operations are not decoded by the tool.
No claim is made that all existing MegaCMD behaviours match the TM-1.

Timer inference used for RC3:
At 0x00f4..0x0120 the firmware configures asynchronous UART high-speed mode
with SPBRG 0x27 for normal 31,250 baud, implying a 20 MHz UART/system clock.
T0CON 0x87 selects internal Fosc/4, 16-bit counting and 1:256 prescale.
The ISR reloads TMR0 with 0xfd00, yielding 768 * 256 * 4 / 20 MHz =
39.3216 ms per timer tick. The sensing transmit counter is tested above 3
and the receive counter above 10. That implies roughly 118-157 ms sensing
and 393-433 ms receive expiry depending on phase, plus foreground latency.
RC3 therefore uses 150 ms transmit and 400 ms receive with a 450 ms
quiet transition guard. These are static register/timing deductions, not
measurements of a physical TM-1. Microchip's PIC18 timer/UART register
definitions support the calculation; the user manual describes nominal
150/300 ms TurboMIDI sensing timing.
```

Only these analysis notes are included. Elektron's firmware archive and decoded program are not distributed with this project.
