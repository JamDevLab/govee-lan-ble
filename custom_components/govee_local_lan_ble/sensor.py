"""Diagnose-Sensor: aktiver Transport (LAN / BLE)."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GoveeConfigEntry
from .entity import GoveeEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GoveeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([GoveeTransportSensor(entry.runtime_data)])


class GoveeTransportSensor(GoveeEntity, SensorEntity):
    _attr_translation_key = "transport"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["lan", "ble", "none"]

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.config_entry.unique_id}_transport"

    @property
    def native_value(self) -> str:
        return self.coordinator.data.transport

    @property
    def extra_state_attributes(self) -> dict:
        c = self.coordinator
        return {"host": c.host, "ble_address": c.ble.address if c.ble else None,
                "mode": c.transport_mode}
