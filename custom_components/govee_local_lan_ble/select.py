"""Select entity: connection mode (auto / LAN only / BLE only)."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GoveeConfigEntry
from .const import TRANSPORT_AUTO, TRANSPORT_BLE, TRANSPORT_LAN
from .entity import GoveeEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GoveeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([GoveeTransportSelect(entry.runtime_data)])


class GoveeTransportSelect(GoveeEntity, SelectEntity):
    _attr_translation_key = "transport_mode"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.config_entry.unique_id}_transport_mode"
        options = [TRANSPORT_AUTO]
        if coordinator.host or coordinator.device_id:
            options.append(TRANSPORT_LAN)
        if coordinator.ble:
            options.append(TRANSPORT_BLE)
        self._attr_options = options

    @property
    def available(self) -> bool:
        # always usable, even if the current transport is offline
        return True

    @property
    def current_option(self) -> str:
        return self.coordinator.transport_mode

    async def async_select_option(self, option: str) -> None:
        if option not in self.options:
            raise HomeAssistantError(f"Mode '{option}' not available for this device")
        await self.coordinator.async_set_transport_mode(option)
        self.async_write_ha_state()
