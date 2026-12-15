"""Govee Local LAN BLE: LAN API (UDP) with BLE fallback."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import (
    CONF_BLE_BRIGHTNESS_MAX,
    CONF_BLE_COLOR_MODE,
    CONF_TRANSPORT,
    DEFAULT_BLE_BRIGHTNESS_MAX,
    DEFAULT_BLE_COLOR_MODE,
    DOMAIN,
)
from .coordinator import GoveeCoordinator
from .lan import GoveeLanHub

PLATFORMS = [Platform.LIGHT, Platform.SELECT, Platform.SENSOR]

type GoveeConfigEntry = ConfigEntry[GoveeCoordinator]


async def async_get_hub(hass: HomeAssistant) -> GoveeLanHub:
    """Einen gemeinsamen UDP-Hub pro HA-Instanz verwenden (Port 4002)."""
    hub: GoveeLanHub | None = hass.data.get(DOMAIN)
    if hub is None:
        hub = hass.data[DOMAIN] = GoveeLanHub()
    return hub


async def async_setup_entry(hass: HomeAssistant, entry: GoveeConfigEntry) -> bool:
    hub = await async_get_hub(hass)
    try:
        await hub.async_start()
    except OSError as err:
        raise ConfigEntryNotReady(str(err)) from err

    coordinator = GoveeCoordinator(hass, entry, hub)
    try:
        await coordinator.async_config_entry_first_refresh()
    except ConfigEntryNotReady:
        await hub.async_stop()
        raise
    entry.runtime_data = coordinator
    coordinator.reload_options = _relevant_options(entry)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


def _relevant_options(entry: GoveeConfigEntry) -> dict:
    """Options whose change needs a reload (not the connection mode)."""
    return {k: v for k, v in entry.options.items() if k != CONF_TRANSPORT}


async def _async_reload(hass: HomeAssistant, entry: GoveeConfigEntry) -> None:
    coordinator = entry.runtime_data
    mode = entry.options.get(CONF_TRANSPORT)
    if mode and mode != coordinator.transport_mode:
        # Mode changed in the options dialog -> apply live
        coordinator.transport_mode = mode
        await coordinator.async_refresh()
    if _relevant_options(entry) != coordinator.reload_options:
        await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: GoveeConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        await entry.runtime_data.async_shutdown()
        await entry.runtime_data.hub.async_stop()
    return ok


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """1.1 -> 1.2: BLE default for H6159 with Wi-Fi (0d, brightness 1-100 %)."""
    if entry.version > 1:
        return False
    if entry.version == 1 and entry.minor_version < 2:
        options = dict(entry.options)
        if int(options.get(CONF_BLE_BRIGHTNESS_MAX, 100)) == 255:
            options[CONF_BLE_BRIGHTNESS_MAX] = DEFAULT_BLE_BRIGHTNESS_MAX
        if options.get(CONF_BLE_COLOR_MODE) == "02":
            options[CONF_BLE_COLOR_MODE] = DEFAULT_BLE_COLOR_MODE
        hass.config_entries.async_update_entry(entry, options=options, minor_version=2)
    return True
