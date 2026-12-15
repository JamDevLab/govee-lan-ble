"""Config Flow: LAN-Scan / manuelle IP, optional BLE-Adresse, BLE-Discovery."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.components import bluetooth
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .const import (
    BLE_COLOR_MODES,
    CONF_BLE_ADDRESS,
    CONF_BLE_BRIGHTNESS_MAX,
    CONF_BLE_COLOR_MODE,
    CONF_DEVICE_ID,
    CONF_POLL_INTERVAL,
    CONF_SKU,
    CONF_TRANSPORT,
    DEFAULT_BLE_BRIGHTNESS_MAX,
    DEFAULT_BLE_COLOR_MODE,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_TRANSPORT,
    DOMAIN,
    TRANSPORTS,
)
from .lan import LanDeviceInfo

_LOGGER = logging.getLogger(__name__)
NO_BLE = "none"


def _short(addr_or_id: str) -> str:
    return addr_or_id.replace(":", "").replace("-", "").upper()[-4:]


def _is_govee_ble(info: BluetoothServiceInfoBleak) -> bool:
    name = (info.name or "").lower()
    return name.startswith(("ihoment_", "govee_", "gbk_", "minger_"))


class GoveeLocalLanBleConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1
    MINOR_VERSION = 2

    def __init__(self) -> None:
        self._lan_devices: dict[str, LanDeviceInfo] = {}
        self._lan: LanDeviceInfo | None = None
        self._ble: BluetoothServiceInfoBleak | None = None

    @staticmethod
    @callback
    def async_get_options_flow(entry: ConfigEntry) -> OptionsFlow:
        return GoveeLocalLanBleOptionsFlow()

    # ------------------------------------------------------------ helpers
    async def _scan(self, host: str | None) -> list[LanDeviceInfo]:
        from . import async_get_hub

        hub = await async_get_hub(self.hass)
        await hub.async_start()
        try:
            return await hub.async_scan(timeout=3.0, host=host)
        finally:
            await hub.async_stop()

    def _ble_candidates(self, sku: str | None, short: str | None) -> dict[str, str]:
        out: dict[str, str] = {}
        try:
            infos = bluetooth.async_discovered_service_info(self.hass, connectable=True)
        except Exception:  # noqa: BLE001 – Bluetooth not set up
            return out
        for info in infos:
            if not _is_govee_ble(info):
                continue
            if sku and sku.upper() not in (info.name or "").upper():
                continue
            label = f"{info.name} ({info.address})"
            if short and _short(info.address) == short:
                label += " ✓"
            out[info.address] = label
        return out

    # ------------------------------------------------------------ user
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = (user_input.get(CONF_HOST) or "").strip() or None
            try:
                devices = await self._scan(host)
            except OSError as err:
                _LOGGER.error("LAN-Scan fehlgeschlagen: %s", err)
                errors["base"] = "port_in_use"
            else:
                if devices:
                    self._lan_devices = {d.device_id: d for d in devices}
                    if len(devices) == 1:
                        self._lan = devices[0]
                        return await self.async_step_ble()
                    return await self.async_step_pick()
                if user_input.get("ble_only"):
                    return await self.async_step_ble()
                errors["base"] = "no_devices"

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_HOST, default=""): str,
                    vol.Optional("ble_only", default=False): bool,
                }
            ),
            errors=errors,
        )

    async def async_step_pick(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._lan = self._lan_devices[user_input[CONF_DEVICE_ID]]
            return await self.async_step_ble()
        options = [
            SelectOptionDict(value=d.device_id, label=f"{d.sku}_{d.short_id} – {d.ip}")
            for d in self._lan_devices.values()
        ]
        return self.async_show_form(
            step_id="pick",
            data_schema=vol.Schema(
                {vol.Required(CONF_DEVICE_ID): SelectSelector(SelectSelectorConfig(options=options))}
            ),
        )

    async def async_step_ble(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        sku = self._lan.sku if self._lan else None
        short = self._lan.short_id if self._lan else None
        if user_input is not None:
            ble = user_input.get(CONF_BLE_ADDRESS) or NO_BLE
            if self._lan is None and ble == NO_BLE:
                return self.async_abort(reason="nothing_configured")
            return await self._create(ble if ble != NO_BLE else None)

        candidates = self._ble_candidates(sku, short)
        options = [SelectOptionDict(value=NO_BLE, label="Kein BLE / No BLE")] + [
            SelectOptionDict(value=a, label=l) for a, l in candidates.items()
        ]
        default = next((a for a in candidates if short and _short(a) == short), NO_BLE)
        return self.async_show_form(
            step_id="ble",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_BLE_ADDRESS, default=default): SelectSelector(
                        SelectSelectorConfig(
                            options=options, custom_value=True, mode=SelectSelectorMode.DROPDOWN
                        )
                    )
                }
            ),
            description_placeholders={"device": f"{sku or 'Govee'}_{short or ''}"},
        )

    async def _create(self, ble_address: str | None) -> ConfigFlowResult:
        lan = self._lan
        sku = lan.sku if lan else (self._ble_sku(ble_address) or "Govee")
        short = lan.short_id if lan else _short(ble_address or "")
        unique_id = f"{sku}_{short}".upper()
        await self.async_set_unique_id(unique_id)
        self._abort_if_unique_id_configured(
            updates={k: v for k, v in {
                CONF_HOST: lan.ip if lan else None,
                CONF_BLE_ADDRESS: ble_address,
            }.items() if v}
        )
        return self.async_create_entry(
            title=f"{sku}_{short}",
            data={
                CONF_HOST: lan.ip if lan else None,
                CONF_DEVICE_ID: lan.device_id if lan else None,
                CONF_SKU: sku,
                CONF_BLE_ADDRESS: ble_address,
            },
        )

    def _ble_sku(self, address: str | None) -> str | None:
        name = self._ble.name if self._ble else None
        if not name and address:
            info = bluetooth.async_last_service_info(self.hass, address, connectable=True)
            name = info.name if info else None
        if name and "_" in name:
            parts = name.split("_")
            if len(parts) >= 2 and parts[1].upper().startswith("H"):
                return parts[1].upper()
        return None

    # ------------------------------------------------------------ bluetooth discovery
    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        self._ble = discovery_info
        sku = self._ble_sku(discovery_info.address) or "Govee"
        await self.async_set_unique_id(f"{sku}_{_short(discovery_info.address)}".upper())
        self._abort_if_unique_id_configured(updates={CONF_BLE_ADDRESS: discovery_info.address})
        self.context["title_placeholders"] = {"name": discovery_info.name or sku}
        return await self.async_step_bluetooth_confirm()

    async def async_step_bluetooth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._ble is not None
        if user_input is not None:
            # look for a matching LAN device (same SKU and short ID preferred)
            sku = self._ble_sku(self._ble.address)
            try:
                devices = await self._scan(None)
            except OSError:
                devices = []
            match = [d for d in devices if not sku or d.sku.upper() == sku]
            exact = [d for d in match if d.short_id == _short(self._ble.address)]
            self._lan = (exact or (match if len(match) == 1 else [None]))[0]
            return await self._create(self._ble.address)
        return self.async_show_form(
            step_id="bluetooth_confirm",
            description_placeholders={"name": self._ble.name or self._ble.address},
        )


class GoveeLocalLanBleOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            user_input[CONF_BLE_BRIGHTNESS_MAX] = int(user_input[CONF_BLE_BRIGHTNESS_MAX])
            return self.async_create_entry(data=user_input)
        o = self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_TRANSPORT, default=o.get(CONF_TRANSPORT, DEFAULT_TRANSPORT)
                    ): SelectSelector(
                        SelectSelectorConfig(options=TRANSPORTS, translation_key="transport")
                    ),
                    vol.Required(
                        CONF_BLE_COLOR_MODE,
                        default=o.get(CONF_BLE_COLOR_MODE, DEFAULT_BLE_COLOR_MODE),
                    ): SelectSelector(
                        SelectSelectorConfig(options=BLE_COLOR_MODES, translation_key="ble_color_mode")
                    ),
                    vol.Required(
                        CONF_BLE_BRIGHTNESS_MAX,
                        default=str(o.get(CONF_BLE_BRIGHTNESS_MAX, DEFAULT_BLE_BRIGHTNESS_MAX)),
                    ): SelectSelector(
                        SelectSelectorConfig(options=["100", "255"], translation_key="ble_brightness_max")
                    ),
                    vol.Required(
                        CONF_POLL_INTERVAL,
                        default=o.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL),
                    ): vol.All(vol.Coerce(int), vol.Range(min=3, max=300)),
                }
            ),
        )
