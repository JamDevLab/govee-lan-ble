# Examples

Both files load the component from `../components` (test) or from GitHub (bedside).

| File | Purpose |
|---|---|
| `govee-test.yaml` | Test setup on any ESP32: switch, buttons, a light, selectors for color command and brightness scale, connection diagnostics |
| `bedside-fallback.yaml` | Motion sensor that lights the strip over BLE only while Home Assistant is unreachable |

## Run the test setup

1. Keep `examples/` and `components/` side by side (the example loads `../components`).
2. Copy `secrets.example.yaml` to `secrets.yaml` and fill in your Wi-Fi.
3. Set `govee_mac` in `govee-test.yaml`.
4. `esphome run govee-test.yaml`, then add the device in Home Assistant.

The strip accepts one BLE connection at a time. Close the Govee app and set the Home Assistant integration to "LAN only" during the test.

## Test procedure

1. Press **Red**. If the strip turns red, color command `0d` is right. Otherwise set "BLE color command" to `02` and press again.
2. Press **Warm white 50 %**. If the strip is clearly too dark, set "BLE brightness scale" to `register`.
3. Watch **BLE connected**: after 60 s without a command it should switch to off.
4. Press **Toggle** several times quickly. The strip should end in the last wanted state.
5. Turn the light off, pick a color, turn it on: the color must arrive. Turn off and on again without changing anything: the strip must come back in its last state.

Put the values that work into your own config as `color_command` and `brightness_scale`. The log (level `VERBOSE`) shows every frame as `TX 33 05 0d ff 00 00 ...`. After each color command the ESP asks the strip for its color (`AA 05 01`) and logs `Color confirmed (format 0x0D)` or retries with the other format when `color_command: auto` is set.
