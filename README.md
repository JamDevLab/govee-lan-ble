# govee-lan-ble

[![HACS](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://hacs.xyz)
[![Validate](https://github.com/JamDevLab/govee-lan-ble/actions/workflows/validate.yml/badge.svg)](https://github.com/JamDevLab/govee-lan-ble/actions/workflows/validate.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue)](LICENSE)

Local control for Govee LED strips, without cloud or account. The repository holds two parts that speak the same protocol:

- a **Home Assistant integration** that uses the official Govee LAN API (UDP) and falls back to Bluetooth LE when the LAN command is not confirmed,
- an **ESPHome component** that drives the strip directly over BLE, for an ESP32 that must keep working when Home Assistant or Wi-Fi is down.

Built and tested with the **Govee H6159** only. Other models may work over the LAN API; see [docs/models.md](docs/models.md).

> This project is not affiliated with or endorsed by Govee. "Govee" and "H6159" belong to their owners.

## Features

- **LAN first**: discovery by multicast or by IP, status poll every 10 s, finds the device again after a DHCP change.
- **BLE fallback**: connects only when needed, sends keep-alives, disconnects after 60 s idle. Works through Home Assistant's Bluetooth integration and ESPHome Bluetooth proxies.
- **Fast clicks are safe**: commands run in order and only the last wanted state is verified.
- **Full light control**: on/off, brightness, RGB color, color temperature 2000–9000 K.
- **Extra entities**: a connection mode selector (Auto / LAN only / BLE only, also usable in automations) and a diagnostic sensor that shows the active connection.
- **ESPHome component**: color, color temperature, brightness, automatic check of the color the strip reports, runtime switches for the color format and brightness scale.
- **No extra Python packages** in the integration.

## Privacy

No cloud, no account, no analytics. Traffic stays in your network (UDP to the strip) or goes directly to it over Bluetooth.

## Home Assistant integration

### Requirements

1. Enable **LAN control** in the Govee app: device → settings → LAN control.
2. Home Assistant and the strip are in the same network or VLAN. Multicast `239.255.255.250` and UDP `4001`–`4003` are not blocked.
3. UDP port `4002` is used by one program per host. Remove or disable the built-in "Govee lights local" integration, govee2mqtt and homebridge-govee first.
4. For BLE (optional): a Bluetooth adapter in Home Assistant or an ESPHome Bluetooth proxy in range.

### Install

With the built-in Marketplace (Home Assistant 2026.12 and later) or with HACS on older versions:

1. Open the store: Marketplace in the settings, or HACS → Integrations.
2. Add `https://github.com/JamDevLab/govee-lan-ble` as a custom repository of type **Integration** (HACS: ⋮ → Custom repositories). The menu names can differ between versions.
3. Install "Govee Local LAN BLE" and restart Home Assistant.

Manual install: copy `custom_components/govee_local_lan_ble` to `/config/custom_components/` and restart.

### Set up

Settings → Devices & services → **Add integration** → "Govee Local LAN BLE".

1. Leave the IP empty for automatic discovery, or enter the IP of the strip.
2. Optionally pick the BLE address. The matching one is marked with ✓.

If the strip is found via Bluetooth first, Home Assistant offers it and looks for the matching LAN device. A device without LAN can be added with "Continue without LAN (BLE only)".

### Entities

| Entity | Purpose |
|---|---|
| `light.*` | the light: on/off, brightness, RGB, color temperature |
| `select.*_connection_mode` | Auto / LAN only / BLE only; takes effect immediately |
| `sensor.*_connection` (diagnostic) | active connection: `lan`, `ble` or `none` |

Switch the mode from an automation:

```yaml
action: select.select_option
target:
  entity_id: select.h6159_a5ee_connection_mode
data:
  option: lan   # auto | lan | ble
```

### Options

Gear icon on the integration entry.

| Option | Default | Meaning |
|---|---|---|
| Connection | Auto | Auto (LAN, BLE fallback) / LAN only / BLE only |
| BLE color command | `0d` | `0d` (H6159 with Wi-Fi), `02` (pure-BLE controllers), `15` (segmented/RGBIC) |
| BLE brightness scale | `100` | 1–100 % (H6159 with Wi-Fi) or 6–254 (pure-BLE controllers) |
| Poll interval | 10 s | How often the status is requested |

The H6159 exists in two controller variants. If the color is wrong over BLE, change the color command. If the strip looks far too dark, change the brightness scale. Details in [docs/protocol.md](docs/protocol.md).

## ESPHome component

The folder `components/govee_ble` controls the strip over BLE from an ESP32. Use it when the ESP must work without Home Assistant, for example a motion sensor at the bed that should still switch the strip. In normal operation Home Assistant stays in charge and the ESP does not hold a BLE connection.

```yaml
external_components:
  - source: github://JamDevLab/govee-lan-ble@main
    components: [govee_ble]

esp32_ble_tracker:
  scan_parameters:
    active: false

ble_client:
  - mac_address: "AA:BB:CC:DD:A5:EE"
    id: govee_client
    auto_connect: false        # the component connects when a command arrives

light:
  - platform: govee_ble
    name: "Strip"
    ble_client_id: govee_client
    restore_mode: ALWAYS_OFF
```

### Options

| Option | Default | Meaning |
|---|---|---|
| `color_command` | `0d` | `0d`, `02`, `15` or `auto` (retries with the other format if the strip does not report the color) |
| `brightness_scale` | `percent` | `percent` (1–100) or `register` (6–254) |
| `power_on_delay` | `300ms` | wait after "on" before a color is sent; without it the strip overwrites the color with its saved one |
| `idle_timeout` | `60s` | disconnect after this idle time; `0s` keeps the connection (see below) |
| `keep_alive_interval` | `2s` | keep-alive while connected |
| `command_timeout` | `30s` | how long a command is retried before it is dropped |

### Behavior

- **Power-on restores the last state.** The strip does this itself. The component sends color or brightness only when you changed them explicitly, the same way the integration does.
- **One BLE connection at a time.** The strip refuses a second client. Close the Govee app and set the Home Assistant integration to "LAN only" while the ESP is connected. Do not set `idle_timeout: 0s` unless you want the ESP to hold the strip permanently.
- **Radio sharing.** Wi-Fi and BLE share one radio on the ESP32. The default of connecting on demand keeps the load low.

### Examples

- [examples/govee-test.yaml](examples/govee-test.yaml): test setup with buttons, a light, and selectors for color format and brightness scale. See [examples/README.md](examples/README.md).
- [examples/bedside-fallback.yaml](examples/bedside-fallback.yaml): a motion sensor that lights the strip over BLE only while Home Assistant is unreachable.

## Troubleshooting

**Test script without Home Assistant** (stop Home Assistant first because of port 4002):

```bash
python3 tools/govee_cli.py lan scan
python3 tools/govee_cli.py lan status 192.168.1.50
python3 tools/govee_cli.py lan color 192.168.1.50 255 0 0

pip install bleak
python3 tools/govee_cli.py ble scan
python3 tools/govee_cli.py ble color AA:BB:CC:DD:A5:EE 255 0 0 0d   # then try 02 and 15
python3 tools/govee_cli.py ble bright AA:BB:CC:DD:A5:EE 50          # half brightness? scale 100 is right
```

**Debug log:**

```yaml
logger:
  logs:
    custom_components.govee_local_lan_ble: debug
```

The log shows every UDP packet (`TX`/`RX`) and every BLE frame in hex. On the ESP, set the logger to `VERBOSE` to see `TX 33 05 0d ff 00 00 ...`.

| Problem | Fix |
|---|---|
| "UDP port 4002 in use" | remove "Govee lights local", govee2mqtt or homebridge-govee |
| No device found | check LAN control in the app, enter the IP manually, allow multicast in the router/VLAN |
| BLE does not connect | only one BLE connection per strip: close the Govee app, disconnect other BLE clients |
| Wrong color over BLE | try another color command (`0d` / `02` / `15`) |
| Strip far too dark over BLE | switch the brightness scale |

## Protocol

| Channel | Target | Commands |
|---|---|---|
| LAN discovery | `239.255.255.250:4001`, answer to `:4002` | `scan` |
| LAN control | `<ip>:4003`, answer to `:4002` | `turn`, `brightness`, `colorwc`, `devStatus` |
| BLE | service `…1910`, write `…2b11`, notify `…2b10` | `33 01` power, `33 04` brightness, `33 05 …` color, `AA 01` keep-alive |

BLE frames are 20 bytes: 19 data bytes (zero padded) and one XOR checksum. See [docs/protocol.md](docs/protocol.md).

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest tests
```

The tests run against a simulated Govee device on `127.0.0.1` and cover setup, light control, options, the BLE fallback, fast double clicks, the mode selector and the frame vectors in `protocol/vectors.json`. CI also compiles `examples/govee-test.yaml` with ESPHome.

## Contributing

Bug reports and model reports are welcome, see [CONTRIBUTING.md](CONTRIBUTING.md). Report vulnerabilities privately, see [SECURITY.md](SECURITY.md).

## AI assistance

This project was developed with the help of AI tools (Claude by Anthropic). The maintainer set the requirements, made the design decisions and reviewed and tested the results.

The Python code is covered by automated tests (`.venv/bin/pytest tests`). The ESPHome component is compiled in CI but has been tried on one device only (Govee H6159). The BLE protocol is based on observations from other open projects and on tests with that device; it is not an official Govee specification. Please report bugs as an issue and security vulnerabilities privately (see [SECURITY.md](SECURITY.md)).

## License

[Apache-2.0](LICENSE).
