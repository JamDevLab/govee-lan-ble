"""Base class for entities."""
from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_BLE_ADDRESS, CONF_SKU, DOMAIN
from .coordinator import GoveeCoordinator


class GoveeEntity(CoordinatorEntity[GoveeCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: GoveeCoordinator) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        connections = set()
        if ble := entry.data.get(CONF_BLE_ADDRESS):
            connections.add((CONNECTION_BLUETOOTH, ble.upper()))
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id or entry.entry_id)},
            connections=connections,
            manufacturer="Govee",
            model=entry.data.get(CONF_SKU, "Govee"),
            name=entry.title,
        )
