# Changelog

All notable changes are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.1.0] - 2026-12-15

### Added

- ESPHome component `govee_ble` in the same repository: color, color temperature and brightness over BLE, with examples for a test setup and a motion-sensor fallback.
- Shared protocol documentation (`docs/protocol.md`), model status (`docs/models.md`) and frame test vectors.
- Issue forms for bug reports and model reports, pull request template, Dependabot for GitHub Actions.
- CI compiles the ESPHome example.

### Changed

- The project moved to the repository `govee-lan-ble`. The license changed from MIT to Apache-2.0 before the first public release.
- README rewritten in English; all code comments and log messages are English now.

### Fixed

- ESP32: when switching on, color and brightness are sent only if they were changed explicitly, like in the Home Assistant integration. A color picked while the light was off no longer gets lost.

## [1.0.2] - 2026-12-09

### Changed

- BLE default for the H6159 with Wi-Fi: color command `33 05 0D`, brightness 1–100 %. Existing entries with 255 / `02` are migrated once.
- Select fields for color format and brightness scale have readable labels.

## [1.0.1] - 2026-12-09

### Fixed

- BLE: brightness on scale 255 is sent as register 6–254 like the Govee app does (original controller H6159 HW 1.00.xx).

## [1.0.0] - 2026-12-09

### Added

- Local control through the Govee LAN API (UDP) with multicast discovery and IP re-discovery.
- BLE fallback (Bluetooth integration or ESPHome proxy) that connects on demand.
- "Connection mode" select entity (Auto / LAN only / BLE only) and a diagnostic "Connection" sensor.

### Fixed

- Fast clicks no longer trigger repeated commands.
