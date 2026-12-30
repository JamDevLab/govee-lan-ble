"""Govee BLE control (20-byte frames with XOR checksum).

Frame layout:  [type, command, payload ..., 0x00 padding] (19 bytes) + XOR(19 bytes)
  * 0x33 = write, 0xAA = read / keep-alive
  * 33 01 01|00         -> on/off
  * 33 04 <bright>      -> brightness (0-255 or 0-100, model dependent)
  * 33 05 02 R G B      -> color (mode "02"), alternatively 0D or 15 (segmented)
  * AA 01               -> keep-alive / query on/off (answer via notify)
  * AA 04               -> query brightness
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from bleak.backends.device import BLEDevice
from bleak_retry_connector import (
    BleakClientWithServiceCache,
    BleakError,
    establish_connection,
)

from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant

from .const import (
    BLE_COLOR_MODE_1501,
    BLE_COLOR_MODE_SEG,
    BLE_NOTIFY_UUID,
    BLE_WRITE_UUID,
)

_LOGGER = logging.getLogger(__name__)

KEEP_ALIVE_INTERVAL = 2.0
IDLE_DISCONNECT = 60.0


def build_frame(payload: bytes | list[int]) -> bytes:
    """Pad the payload to 19 bytes and append the XOR checksum."""
    data = bytearray(payload)
    if len(data) > 19:
        raise ValueError("Payload too long")
    data.extend(b"\x00" * (19 - len(data)))
    checksum = 0
    for byte in data:
        checksum ^= byte
    data.append(checksum & 0xFF)
    return bytes(data)


def color_payload(mode: str, rgb: tuple[int, int, int]) -> list[int]:
    r, g, b = rgb
    if mode == BLE_COLOR_MODE_SEG:
        # 33 05 15 01 R G B 00 00 00 00 00 FF FF  -> alle Segmente
        return [0x33, 0x05, 0x15, 0x01, r, g, b, 0, 0, 0, 0, 0, 0xFF, 0xFF]
    if mode == BLE_COLOR_MODE_1501:
        return [0x33, 0x05, 0x0D, r, g, b]
    return [0x33, 0x05, 0x02, r, g, b]


@dataclass
class BleState:
    on: bool | None = None
    brightness_raw: int | None = None


class GoveeBleClient:
    """Connection handling and commands for one Govee BLE device."""

    def __init__(
        self,
        hass: HomeAssistant,
        address: str,
        color_mode: str,
        brightness_max: int,
    ) -> None:
        self.hass = hass
        self.address = address.upper()
        self.color_mode = color_mode
        self.brightness_max = brightness_max
        self._client: BleakClientWithServiceCache | None = None
        self._lock = asyncio.Lock()
        self._keep_alive_task: asyncio.Task | None = None
        self._idle_handle: asyncio.TimerHandle | None = None
        self._state = BleState()
        self._state_event = asyncio.Event()

    # ------------------------------------------------------------ helpers
    def _ble_device(self) -> BLEDevice | None:
        try:
            return bluetooth.async_ble_device_from_address(
                self.hass, self.address, connectable=True
            )
        except Exception:  # Bluetooth integration not loaded  # noqa: BLE001
            return None

    @property
    def available(self) -> bool:
        """Is the device currently visible and reachable over BLE?"""
        return self._client is not None and self._client.is_connected or (
            self._ble_device() is not None
        )

    def _on_disconnect(self, _client) -> None:
        _LOGGER.debug("%s: BLE getrennt", self.address)
        self._client = None
        if self._keep_alive_task:
            self._keep_alive_task.cancel()
            self._keep_alive_task = None

    def _on_notify(self, _char, data: bytearray) -> None:
        _LOGGER.debug("%s: BLE RX %s", self.address, data.hex())
        if len(data) < 3 or data[0] != 0xAA:
            return
        if data[1] == 0x01:
            self._state.on = data[2] == 0x01
            self._state_event.set()
        elif data[1] == 0x04:
            self._state.brightness_raw = data[2]
            self._state_event.set()

    async def _ensure_connected(self) -> BleakClientWithServiceCache:
        if self._client and self._client.is_connected:
            self._reset_idle_timer()
            return self._client
        device = self._ble_device()
        if device is None:
            raise BleakError(f"BLE device {self.address} not in range")
        client = await establish_connection(
            BleakClientWithServiceCache,
            device,
            f"Govee {self.address}",
            disconnected_callback=self._on_disconnect,
            max_attempts=3,
        )
        try:
            await client.start_notify(BLE_NOTIFY_UUID, self._on_notify)
        except BleakError as err:  # Notify ist optional
            _LOGGER.debug("%s: Notify not available: %s", self.address, err)
        self._client = client
        self._keep_alive_task = self.hass.async_create_background_task(
            self._keep_alive(), f"govee_ble_keepalive_{self.address}"
        )
        self._reset_idle_timer()
        _LOGGER.debug("%s: BLE connected", self.address)
        return client

    def _reset_idle_timer(self) -> None:
        if self._idle_handle:
            self._idle_handle.cancel()
        self._idle_handle = self.hass.loop.call_later(
            IDLE_DISCONNECT,
            lambda: self.hass.async_create_task(self.async_disconnect()),
        )

    async def _keep_alive(self) -> None:
        try:
            while self._client and self._client.is_connected:
                await asyncio.sleep(KEEP_ALIVE_INTERVAL)
                async with self._lock:
                    if self._client and self._client.is_connected:
                        await self._client.write_gatt_char(
                            BLE_WRITE_UUID, build_frame([0xAA, 0x01]), response=False
                        )
        except (BleakError, asyncio.CancelledError, AttributeError):
            pass

    async def _write(self, *payloads: list[int]) -> None:
        async with self._lock:
            client = await self._ensure_connected()
            for payload in payloads:
                frame = build_frame(payload)
                _LOGGER.debug("%s: BLE TX %s", self.address, frame.hex())
                await client.write_gatt_char(BLE_WRITE_UUID, frame, response=False)
                await asyncio.sleep(0.05)

    # ------------------------------------------------------------ public
    async def async_disconnect(self) -> None:
        if self._idle_handle:
            self._idle_handle.cancel()
            self._idle_handle = None
        if self._keep_alive_task:
            self._keep_alive_task.cancel()
            self._keep_alive_task = None
        client, self._client = self._client, None
        if client and client.is_connected:
            try:
                await client.disconnect()
            except BleakError:
                pass

    async def turn(self, on: bool) -> None:
        await self._write([0x33, 0x01, 0x01 if on else 0x00])

    async def brightness(self, pct: int) -> None:
        pct = max(1, min(100, pct))
        if self.brightness_max == 100:
            value = pct
        else:
            # Original controller: register 6..254, same mapping as the Govee app
            value = (6 * 100 + (pct - 1) * (254 - 6 + 3)) // 100
        await self._write([0x33, 0x04, value])

    async def color_rgb(self, rgb: tuple[int, int, int]) -> None:
        await self._write(color_payload(self.color_mode, rgb))

    async def query_state(self, timeout: float = 2.0) -> BleState:
        """Query on/off and brightness via notify (if the device supports it)."""
        self._state_event.clear()
        await self._write([0xAA, 0x01], [0xAA, 0x04])
        try:
            await asyncio.wait_for(self._state_event.wait(), timeout)
            await asyncio.sleep(0.2)  # zweite Antwort abwarten
        except TimeoutError:
            pass
        return BleState(self._state.on, self._state.brightness_raw)

    def brightness_pct_from_raw(self, raw: int) -> int:
        if self.brightness_max == 100:
            return max(0, min(100, raw))
        if raw <= 0:
            return 0
        return max(1, min(100, round((raw - 6) * 100 / 251) + 1))
