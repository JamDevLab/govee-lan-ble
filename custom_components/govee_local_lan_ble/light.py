"""Light entity."""
from __future__ import annotations

from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_RGB_COLOR,
    ColorMode,
    LightEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import UpdateFailed

from . import GoveeConfigEntry
from .const import MAX_KELVIN, MIN_KELVIN
from .entity import GoveeEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GoveeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([GoveeLight(entry.runtime_data)])


class GoveeLight(GoveeEntity, LightEntity):
    _attr_name = None  # entity is named like the device
    _attr_supported_color_modes = {ColorMode.RGB, ColorMode.COLOR_TEMP}
    _attr_min_color_temp_kelvin = MIN_KELVIN
    _attr_max_color_temp_kelvin = MAX_KELVIN

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.config_entry.unique_id}_light"

    @property
    def is_on(self) -> bool:
        return self.coordinator.data.on

    @property
    def brightness(self) -> int:
        return round(self.coordinator.data.brightness_pct * 255 / 100)

    @property
    def color_mode(self) -> ColorMode:
        return ColorMode.COLOR_TEMP if self.coordinator.data.kelvin else ColorMode.RGB

    @property
    def rgb_color(self) -> tuple[int, int, int]:
        return self.coordinator.data.rgb

    @property
    def color_temp_kelvin(self) -> int | None:
        return self.coordinator.data.kelvin or None

    async def async_turn_on(self, **kwargs: Any) -> None:
        pct = None
        if ATTR_BRIGHTNESS in kwargs:
            pct = max(1, round(kwargs[ATTR_BRIGHTNESS] * 100 / 255))
        try:
            await self.coordinator.async_set(
                on=True,
                brightness_pct=pct,
                rgb=kwargs.get(ATTR_RGB_COLOR),
                kelvin=kwargs.get(ATTR_COLOR_TEMP_KELVIN),
            )
        except (UpdateFailed, Exception) as err:
            raise HomeAssistantError(f"Govee-Befehl fehlgeschlagen: {err}") from err

    async def async_turn_off(self, **kwargs: Any) -> None:
        try:
            await self.coordinator.async_set(on=False)
        except (UpdateFailed, Exception) as err:
            raise HomeAssistantError(f"Govee-Befehl fehlgeschlagen: {err}") from err
