# BLE protocol (Govee H6159)

GATT: service `00010203-0405-0607-0809-0a0b0c0d1910`, write `…2b11`, notify `…2b10`.
Frame: 19 payload bytes (zero padded) + 1 byte XOR of the 19 bytes. `protocol/vectors.json` holds reference payload/frame pairs; `tests/test_protocol.py` checks the Python side against them.

| Command | Payload |
|---|---|
| power | `33 01 01` / `33 01 00` |
| brightness | `33 04 xx` (percent 1–100, or register 6–254 for the pure-BLE controller) |
| color, format `0d` (H6159 with WLAN) | `33 05 0D R G B` |
| color, format `02` (pure-BLE controller) | `33 05 02 R G B` |
| color, format `15` (segmented/RGBIC) | `33 05 15 01 R G B 00 00 00 00 00 FF FF` |
| white (Kelvin), `0d` | `33 05 0D cr cg cb KK KK cr cg cb` (companion color from a 2000–9000 K table) |
| white (Kelvin), `02` | `33 05 02 FF FF FF 01 cr cg cb` |
| query color / keep-alive | `AA 05 01` / `AA 01` |

After power-on wait ~300 ms before sending a color, otherwise the strip restores its last saved color.
The strip accepts one BLE connection at a time.

Sources: [govee-ble-local](https://pypi.org/project/govee-ble-local/) and [teh-hippo/ha-govee-led-ble](https://github.com/teh-hippo/ha-govee-led-ble/issues/636) (protocol observations only, no code copied).
