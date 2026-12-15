# Models

| Model | LAN | BLE | Status |
|---|---|---|---|
| H6159 (RGB strip, with WLAN) | yes | `0d`, percent | tested with the Home Assistant integration |
| H6159 (pure-BLE controller, FW 1.07.02 / HW 1.00.02) | no | `02`, register 6–254 | taken from [teh-hippo/ha-govee-led-ble#636](https://github.com/teh-hippo/ha-govee-led-ble/issues/636), not tested here |
| ESPHome component `govee_ble` | – | `0d`/`02`/`15` | tested on one ESP32 with an H6159 (color, brightness, on/off) |
| other models | LAN-capable lights may work through the LAN API ([model list in govee2mqtt](https://github.com/wez/govee2mqtt/blob/main/docs/SKUS.md)) | unknown | untested |

The maintainer owns only the H6159. Other models are added from user reports (issue form "Model report"), marked as reported until someone confirms them.
