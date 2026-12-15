# govee-lan-ble

Home Assistant integration (`custom_components/govee_local_lan_ble`, LAN API + BLE fallback) and ESPHome component (`components/govee_ble`) for Govee lights. Only the H6159 is available for testing.

## Commands
- Tests: `.venv/bin/pytest tests` (venv: `uv venv --python 3.13 .venv && uv pip install -r requirements_test.txt`)
- Protocol reference: `docs/protocol.md`, vectors in `protocol/vectors.json`. Change a frame format in Python, the ESP C++ and the vectors together.

## Decisions
- License Apache-2.0 without CLA (playbook default).
- Do not add models without a hardware report; mark them "reported" in `docs/models.md`.
- CI compiles `examples/govee-test.yaml` with ESPHome; the component was tried on one ESP32 only.
