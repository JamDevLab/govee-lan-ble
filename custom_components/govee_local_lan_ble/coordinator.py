"""Coordinator: holds the state and picks the transport (LAN preferred, BLE fallback)."""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, replace
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util.color import color_temperature_to_rgb

from .ble import GoveeBleClient
from .const import (
    CONF_BLE_ADDRESS,
    CONF_BLE_BRIGHTNESS_MAX,
    CONF_BLE_COLOR_MODE,
    CONF_DEVICE_ID,
    CONF_POLL_INTERVAL,
    CONF_TRANSPORT,
    DEFAULT_BLE_BRIGHTNESS_MAX,
    DEFAULT_BLE_COLOR_MODE,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_TRANSPORT,
    DOMAIN,
    LAN_MAX_FAILURES,
    TRANSPORT_BLE,
    TRANSPORT_LAN,
)
from .lan import GoveeLanHub, LanState

_LOGGER = logging.getLogger(__name__)

VERIFY_DELAY = 1.5   # s until a LAN command is verified
SETTLE_TIME = 2.0    # s after a command during which polls do not overwrite the optimistic state


@dataclass
class GoveeState:
    on: bool = False
    brightness_pct: int = 100
    rgb: tuple[int, int, int] = (255, 255, 255)
    kelvin: int = 0          # 0 = RGB-Modus
    transport: str = "none"  # "lan" | "ble" | "none"


class GoveeCoordinator(DataUpdateCoordinator[GoveeState]):
    """Polls over LAN (devStatus); falls back to BLE."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, hub: GoveeLanHub) -> None:
        opts = {**entry.data, **entry.options}
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=timedelta(
                seconds=opts.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL)
            ),
        )
        self.hub = hub
        self.host: str | None = entry.data.get(CONF_HOST) or None
        self.device_id: str | None = entry.data.get(CONF_DEVICE_ID)
        self.transport_mode: str = opts.get(CONF_TRANSPORT, DEFAULT_TRANSPORT)
        self._lan_failures = 0 if self.host else LAN_MAX_FAILURES
        self.ble: GoveeBleClient | None = None
        if ble_addr := entry.data.get(CONF_BLE_ADDRESS):
            self.ble = GoveeBleClient(
                hass,
                ble_addr,
                opts.get(CONF_BLE_COLOR_MODE, DEFAULT_BLE_COLOR_MODE),
                int(opts.get(CONF_BLE_BRIGHTNESS_MAX, DEFAULT_BLE_BRIGHTNESS_MAX)),
            )
        self.data = GoveeState()
        self._cmd_lock = asyncio.Lock()
        self._cmd_seq = 0
        self._last_cmd = 0.0
        self._verify_task: asyncio.Task | None = None
        self.reload_options: dict = {}

    # ------------------------------------------------------------ transport
    @property
    def lan_ok(self) -> bool:
        return (
            self.host is not None
            and self.transport_mode != TRANSPORT_BLE
            # with a BLE fallback one missed devStatus is enough to switch
            and self._lan_failures < (1 if self.ble_allowed else LAN_MAX_FAILURES)
        )

    @property
    def ble_allowed(self) -> bool:
        return self.ble is not None and self.transport_mode != TRANSPORT_LAN

    async def _rediscover_ip(self) -> None:
        """Find the IP again by multicast (e.g. after a DHCP change)."""
        if not self.device_id:
            return
        try:
            devices = await self.hub.async_scan(timeout=2.0)
        except OSError:
            return
        for dev in devices:
            if dev.device_id == self.device_id and dev.ip != self.host:
                _LOGGER.info("New IP for %s: %s", self.device_id, dev.ip)
                self.host = dev.ip
                self._lan_failures = 0
                self.hass.config_entries.async_update_entry(
                    self.config_entry,
                    data={**self.config_entry.data, CONF_HOST: dev.ip},
                )

    # ------------------------------------------------------------ polling
    async def _async_update_data(self) -> GoveeState:
        if self.host and self.transport_mode != TRANSPORT_BLE:
            try:
                st = await self.hub.async_status(self.host)
            except (TimeoutError, OSError) as err:
                self._lan_failures += 1
                _LOGGER.debug("LAN devStatus failed (%s): %s", self._lan_failures, err)
                if self._lan_failures >= LAN_MAX_FAILURES:
                    await self._rediscover_ip()
            else:
                self._lan_failures = 0
                if time.monotonic() - self._last_cmd < SETTLE_TIME:
                    return replace(self.data, transport=TRANSPORT_LAN)
                return GoveeState(
                    on=st.on,
                    brightness_pct=st.brightness_pct or self.data.brightness_pct,
                    rgb=st.rgb if st.kelvin == 0 else self.data.rgb,
                    kelvin=st.kelvin,
                    transport=TRANSPORT_LAN,
                )

        # A single lost UDP packet must not make the light unavailable.
        keep = (
            self.host is not None
            and self.transport_mode != TRANSPORT_BLE
            and self._lan_failures < LAN_MAX_FAILURES
            and self.data.transport != "none"
        )
        if self.ble_allowed:
            try:
                bst = await self.ble.query_state()
            except Exception as err:  # noqa: BLE001
                if keep:
                    return self.data
                raise UpdateFailed(f"Reachable over neither LAN nor BLE: {err}") from err
            new = replace(self.data, transport=TRANSPORT_BLE)
            if time.monotonic() - self._last_cmd < SETTLE_TIME:
                return new
            if bst.on is not None:
                new.on = bst.on
            if bst.brightness_raw:
                new.brightness_pct = self.ble.brightness_pct_from_raw(bst.brightness_raw)
            return new

        if keep:
            return self.data
        raise UpdateFailed("Device not reachable over LAN")

    # ------------------------------------------------------------ commands
    async def async_set(
        self,
        *,
        on: bool,
        brightness_pct: int | None = None,
        rgb: tuple[int, int, int] | None = None,
        kelvin: int | None = None,
    ) -> None:
        """Send a command over the best available transport.

        * Commands are serialized (lock) so fast clicks cannot overtake each other.
        * Each new command cancels the verification of the previous one. Only
          the last wanted state is verified and, if needed, repeated exactly once.
        """
        async with self._cmd_lock:
            self._cmd_seq += 1
            seq = self._cmd_seq
            if self._verify_task and not self._verify_task.done():
                self._verify_task.cancel()
            cmd = {"on": on, "brightness_pct": brightness_pct, "rgb": rgb, "kelvin": kelvin}

            if self.lan_ok:
                used = TRANSPORT_LAN
                self._send_lan(**cmd)
            elif self.ble_allowed:
                used = TRANSPORT_BLE
                await self._send_ble(**cmd)
            else:
                raise UpdateFailed("No transport available (check mode/connection)")
            self._last_cmd = time.monotonic()

            # optimistisches Update
            new = replace(self.data, on=on, transport=used)
            if brightness_pct is not None:
                new.brightness_pct = brightness_pct
            if rgb is not None:
                new.rgb, new.kelvin = rgb, 0
            elif kelvin is not None:
                new.kelvin = kelvin
            self.async_set_updated_data(new)

            if used == TRANSPORT_LAN:
                # UDP has no acknowledgement -> later verify only the LAST command
                self._verify_task = self.config_entry.async_create_background_task(
                    self.hass, self._verify(seq, cmd), "govee_lan_verify"
                )

    def _send_lan(self, *, on, brightness_pct, rgb, kelvin) -> None:
        ip = self.host
        self.hub.turn(ip, on)
        if not on:
            return
        if rgb is not None:
            self.hub.color_rgb(ip, rgb)
        elif kelvin is not None:
            self.hub.color_temp(ip, kelvin)
        if brightness_pct is not None:
            self.hub.brightness(ip, brightness_pct)

    async def _send_ble(self, *, on, brightness_pct, rgb, kelvin) -> None:
        await self.ble.turn(on)
        if not on:
            return
        if rgb is not None:
            await self.ble.color_rgb(rgb)
        elif kelvin is not None:
            # BLE: send color temperature as an RGB approximation
            r, g, b = color_temperature_to_rgb(kelvin)
            await self.ble.color_rgb((int(r), int(g), int(b)))
        if brightness_pct is not None:
            await self.ble.brightness(brightness_pct)

    @staticmethod
    def _settings_match(st: LanState, cmd: dict) -> bool:
        """Brightness and color as wanted? Strips round values, so small differences count as equal."""
        if not cmd["on"]:
            return True
        pct, rgb, kelvin = cmd["brightness_pct"], cmd["rgb"], cmd["kelvin"]
        if pct is not None and abs(st.brightness_pct - max(1, min(100, pct))) > 2:
            return False
        if rgb is not None:
            return all(abs(a - b) <= 5 for a, b in zip(st.rgb, rgb, strict=True))
        return kelvin is None or abs(st.kelvin - kelvin) <= 100

    async def _verify(self, seq: int, cmd: dict) -> None:
        """Check that the last LAN command arrived; otherwise repeat once."""
        await asyncio.sleep(VERIFY_DELAY)
        for attempt in ("lan", "ble"):
            if seq != self._cmd_seq:
                return  # a newer command exists -> this check is obsolete
            try:
                st = await self.hub.async_status(self.host)
            except (TimeoutError, OSError):
                st = None
            if seq != self._cmd_seq:
                return
            # Wrong brightness or color is repeated over LAN only: the strip answers there, BLE would not help.
            if st is not None and st.on == cmd["on"] and (attempt == "ble" or self._settings_match(st, cmd)):
                self._lan_failures = 0
                self.async_set_updated_data(replace(self.data, transport=TRANSPORT_LAN))
                return
            async with self._cmd_lock:
                if seq != self._cmd_seq:
                    return
                if attempt == "lan" and self.transport_mode != TRANSPORT_BLE:
                    _LOGGER.debug("LAN command not confirmed -> repeat once over LAN")
                    self._send_lan(**cmd)
                elif attempt == "ble" and self.ble_allowed:
                    _LOGGER.debug("LAN command still not confirmed -> repeat once over BLE")
                    try:
                        await self._send_ble(**cmd)
                    except Exception as err:  # noqa: BLE001
                        _LOGGER.debug("BLE repeat failed: %s", err)
                        return
                    self.async_set_updated_data(replace(self.data, transport=TRANSPORT_BLE))
                    return
                else:
                    return
                self._last_cmd = time.monotonic()
            await asyncio.sleep(VERIFY_DELAY)

    async def async_set_transport_mode(self, mode: str) -> None:
        """Verbindungsmodus live umschalten (ohne Neuladen)."""
        self.transport_mode = mode
        self._lan_failures = 0
        if mode == TRANSPORT_LAN and self.ble:
            await self.ble.async_disconnect()
        self.hass.config_entries.async_update_entry(
            self.config_entry,
            options={**self.config_entry.options, CONF_TRANSPORT: mode},
        )
        await self.async_refresh()

    async def async_shutdown(self) -> None:
        if self._verify_task and not self._verify_task.done():
            self._verify_task.cancel()
        await super().async_shutdown()
        if self.ble:
            await self.ble.async_disconnect()
