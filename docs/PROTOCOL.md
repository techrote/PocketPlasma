# PP-USB-001 — bidirectional USB CDC protocol

Dedicated USB CDC ACM at 115200 nominal baud; this is a USB configuration convention. Direct WebSerial and the explicit loopback bridge share the same payloads. The browser asserts DTR after opening the selected port because TinyUSB uses that signal to recognise an active CDC host. It does not toggle RTS or send a bootloader command. The [Web Serial signal contract](https://serial.spec.whatwg.org/#dom-serialport-setsignals) defines the explicit operation; hardware enumeration remains a separate acceptance test.

## Device to host: bounded JSON records

UTF-8, **at most 512 bytes before the newline terminator**, one object per line:

```json
{"v":1,"type":"hello","device":"PocketPlasma-S3","leds":64}
{"v":1,"type":"imu","seq":123,"ms":45678,"pitch":-4.2,"roll":17.3,"yawRate":22.5,"shake":false,"touch":0,"boot":false}
```

| Field | Contract |
|---|---|
| `v` | Integer 1 |
| `seq` | Unsigned 16-bit sample sequence; wraps modulo 65,536 |
| `ms` | Unsigned 32-bit device uptime; wraps naturally; use host reception time for freshness |
| `pitch`, `roll` | Finite degrees in −180…180 |
| `yawRate` | Finite body gyro Z rate in −4,000…4,000 degrees/second; no absolute heading |
| `shake`, `boot` | JSON booleans; BOOT rising edge requests re-centre |
| `touch` | Integer 0…3 reserved for left/right bits; current firmware always sends 0 |

A sequence is newer exactly when `0 < ((next - previous) mod 65536) < 32768`. A valid Hello resets the sequence history, permitting reboot recovery. A Hello must identify `PocketPlasma-S3` and 64 LEDs. Receivers canonicalise valid records and discard unknown properties, malformed/missing/non-finite values, stale sequences and unknown versions/types.

Framing is byte-based: an oversized or malformed UTF-8 line is discarded through its terminator, then parsing resumes on the next complete line. PocketPlasma requires BOM-free UTF-8 records: both host decoders reject a leading UTF-8 BOM, including on Hello. LF and CRLF endings are accepted; the optional CR counts toward the 512-byte limit before LF. Input chunks larger than 8,192 bytes are bounded/rejected by the host decoder. A malformed line must not discard the following valid line in the same read. The Python bridge enforces the same schema and line limits.

Firmware retains one active JSON record and one newest unsent record in fixed 256-byte slots. Partial CDC writes advance within the active record; they never splice the start of a newer sample into an unfinished line. Hello takes priority. The bridge separately preserves one pending Hello and the newest IMU sample while a slow WebSocket drains.

Browser decoder delivery is capped at 64 records per input chunk. Its most recent valid Hello supersedes earlier delivery items in that chunk and is retained with up to 63 newest following IMUs; without a Hello, the newest 64 IMUs are delivered. Validation and sequence tracking still process every complete record in the permitted chunk. The Python decoder returns its validated records to the bridge's separate Hello/newest-IMU slot; that delivery policy does not change the shared validation contract.

No valid device sample for 750 ms neutralises transient motion and ends an active take. The worker independently expires its motion lease after 750 ms. Reconnection requires a new explicit transport instance; old callbacks cannot reanimate a discarded source.

## Host to device: fixed binary LED packet

All multibyte fields use little-endian order.

| Offset | Length | Field |
|---|---:|---|
| 0 | 2 | Magic `A5 5A` |
| 2 | 1 | Version `01` |
| 3 | 1 | Command `4C` (`L`) |
| 4 | 2 | Frame sequence, unsigned 16-bit |
| 6 | 2 | Payload length = 192 |
| 8 | 192 | 64 consecutive RGB888 pixels (R, G, B) |
| 200 | 2 | CRC16 CCITT-FALSE |

CRC polynomial `0x1021`, initial value `0xFFFF`, no reflection, xorout 0. Compute across bytes 2–199 inclusive, excluding magic and CRC. Reference `crc16("123456789") == 0x29B1`; complete frame size is 202 bytes.

Bad length/type/version/CRC and duplicate/stale sequences are rejected. After a damaged or truncated packet, the streaming parser retains the earliest plausible following header rather than consuming the next good frame. The firmware may re-arm sequence history after two seconds without an accepted packet; partial packet state is cleared at that boundary.

The host paces at **at most 10 Hz**. Direct USB holds one in-flight packet plus one newest unsent packet. Browser WebSocket permits at most approximately two queued frame lengths; the bridge has one newest pending serial packet. There is no packet history or retransmission. Frames already accepted by an OS/WebSocket cannot be revoked; firmware watchdogs remain authoritative.

The board drains a bounded number of bytes per loop, applies the newest accepted frame, and blanks LEDs after **600 ms** without an accepted frame or when sensor freshness is lost. Disconnect/reset clears parser, transmit and freshness state.

## Pixel order and brightness

The host samples a logical row-major 8×8 image, applies selected rotation, mirrors and optional serpentine row ordering, then sends wire-order pixels. Firmware currently maps payload index directly to LED driver index. The logical and wire previews are separately labelled. A five-second commissioning pattern can help an operator verify physical order; it does not prove wiring without an attached board.

Host brightness defaults to 0.18 and is capped at 0.25. Firmware independently scales each pixel so its largest component is at most **24/255**. These provisional limits remain unchanged; only physical thermal/electrical testing could justify a revision.

## Ownership and qualification

One hardware transport is active at a time. Simulated and replayed motion remain explicitly identified. The bridge is an opt-in loopback service with one client and a configured exact Origin whitelist; it is not a general serial command endpoint or protection against malicious local software.

Node/Python tests cover matching validation, CRC, queues, cancellation and wrapping. Native C sanitiser fixtures cover corruption recovery and partial transmit writes. Real browser → WebSocket → Python → pseudo-terminal → native C tests exercise both directions without hardware. USB permissions, actual CDC enumeration, axes, LED order and thermals remain physical acceptance gates.

An optional deterministic comparison exercises both actual host decoders with 59 generated cases for BOM, UTF-8, CRLF, exact line/chunk limits and typed numeric fields. It also checks the browser's documented delivery policy against the Python decoder's validated records. This uses only Python and Node.js and stays outside normal test discovery:

```powershell
python tests/protocol_parity.py --output build/protocol-parity.json
```

The compact JSON report records the runtime versions, decoder/corpus file hashes and each case's outcome. No browser, serial port or network service is started.
