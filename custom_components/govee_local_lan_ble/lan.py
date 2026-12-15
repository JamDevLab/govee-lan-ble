"""Govee LAN API (UDP), no external dependencies.

Protocol (officially documented by Govee):
  * Discovery:  HA  --scan-->        239.255.255.250:4001  (multicast) or <ip>:4001
                device --scan reply--> <HA-IP>:4002
  * Control:    HA  --turn/brightness/colorwc/devStatus--> <ip>:4003
                device --devStatus reply--> <HA-IP>:4002

Govee devices ALWAYS answer on port 4002, so only one
process on the host may hold that port. Hence exactly one shared
``GoveeLanHub`` per Home Assistant instance.
"""
from __future__ import annotations

import asyncio
import json
import logging
import socket
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .const import COMMAND_PORT, LISTEN_PORT, MULTICAST_ADDR, SCAN_PORT

_LOGGER = logging.getLogger(__name__)


@dataclass
class LanDeviceInfo:
    """Ergebnis eines LAN-Scans."""

    ip: str
    device_id: str
    sku: str
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def short_id(self) -> str:
        """Last 2 bytes of the ID, e.g. 'A5EE' (as in the app name H6159_A5EE)."""
        return self.device_id.replace(":", "").upper()[-4:]


@dataclass
class LanState:
    """State as reported by devStatus."""

    on: bool
    brightness_pct: int
    rgb: tuple[int, int, int]
    kelvin: int  # 0 = RGB-Modus


class _HubProtocol(asyncio.DatagramProtocol):
    def __init__(self, hub: GoveeLanHub) -> None:
        self._hub = hub

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        self._hub._handle_datagram(data, addr)

    def error_received(self, exc: Exception) -> None:  # pragma: no cover
        _LOGGER.debug("UDP-Fehler: %s", exc)


class GoveeLanHub:
    """Gemeinsamer UDP-Listener auf Port 4002 + Sender."""

    def __init__(self) -> None:
        self._transport: asyncio.DatagramTransport | None = None
        self._status_waiters: dict[str, list[asyncio.Future[dict]]] = {}
        self._scan_callbacks: set[Callable[[LanDeviceInfo], None]] = set()
        self._users = 0

    # ------------------------------------------------------------ lifecycle
    async def async_start(self) -> None:
        self._users += 1
        if self._transport is not None:
            return
        loop = asyncio.get_running_loop()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        try:
            sock.bind(("", LISTEN_PORT))
        except OSError as err:
            sock.close()
            self._users -= 1
            raise OSError(
                f"UDP port {LISTEN_PORT} is in use. Is 'Govee lights local', "
                "govee2mqtt or Homebridge still running on this host?"
            ) from err
        sock.setblocking(False)
        self._transport, _ = await loop.create_datagram_endpoint(
            lambda: _HubProtocol(self), sock=sock
        )
        _LOGGER.debug("Govee LAN Hub lauscht auf UDP %s", LISTEN_PORT)

    async def async_stop(self) -> None:
        self._users = max(0, self._users - 1)
        if self._users == 0 and self._transport is not None:
            self._transport.close()
            self._transport = None

    # ------------------------------------------------------------ receive
    def _handle_datagram(self, data: bytes, addr: tuple[str, int]) -> None:
        try:
            msg = json.loads(data.decode())["msg"]
            cmd, payload = msg["cmd"], msg.get("data", {})
        except (ValueError, KeyError, UnicodeDecodeError):
            _LOGGER.debug("Unbekanntes Paket von %s: %r", addr, data)
            return
        _LOGGER.debug("RX %s %s: %s", addr[0], cmd, payload)

        if cmd == "scan":
            info = LanDeviceInfo(
                ip=payload.get("ip", addr[0]),
                device_id=payload.get("device", ""),
                sku=payload.get("sku", ""),
                raw=payload,
            )
            for cb in list(self._scan_callbacks):
                cb(info)
        elif cmd == "devStatus":
            for fut in self._status_waiters.pop(addr[0], []):
                if not fut.done():
                    fut.set_result(payload)

    # ------------------------------------------------------------ send
    def _send(self, target: tuple[str, int], cmd: str, data: dict[str, Any]) -> None:
        if self._transport is None:
            raise ConnectionError("LAN hub not started")
        packet = json.dumps({"msg": {"cmd": cmd, "data": data}}).encode()
        _LOGGER.debug("TX %s %s", target, packet)
        self._transport.sendto(packet, target)

    def send_command(self, ip: str, cmd: str, data: dict[str, Any]) -> None:
        self._send((ip, COMMAND_PORT), cmd, data)

    async def async_scan(
        self, timeout: float = 3.0, host: str | None = None
    ) -> list[LanDeviceInfo]:
        """Multicast scan (or unicast to ``host``)."""
        found: dict[str, LanDeviceInfo] = {}

        def _cb(info: LanDeviceInfo) -> None:
            found[info.device_id or info.ip] = info

        self._scan_callbacks.add(_cb)
        try:
            target = (host or MULTICAST_ADDR, SCAN_PORT)
            # mehrfach senden, UDP kann verloren gehen
            for _ in range(3):
                self._send(target, "scan", {"account_topic": "reserve"})
                await asyncio.sleep(timeout / 3)
        finally:
            self._scan_callbacks.discard(_cb)
        return list(found.values())

    async def async_status(self, ip: str, timeout: float = 2.0) -> LanState:
        """Query devStatus. Raises TimeoutError if no answer arrives."""
        fut: asyncio.Future[dict] = asyncio.get_running_loop().create_future()
        self._status_waiters.setdefault(ip, []).append(fut)
        try:
            for attempt in range(2):
                self.send_command(ip, "devStatus", {})
                try:
                    data = await asyncio.wait_for(
                        asyncio.shield(fut), timeout / 2 if attempt == 0 else timeout
                    )
                    break
                except TimeoutError:
                    if attempt == 1:
                        raise
        finally:
            waiters = self._status_waiters.get(ip)
            if waiters and fut in waiters:
                waiters.remove(fut)
        color = data.get("color", {}) or {}
        return LanState(
            on=bool(data.get("onOff", 0)),
            brightness_pct=int(data.get("brightness", 0)),
            rgb=(int(color.get("r", 0)), int(color.get("g", 0)), int(color.get("b", 0))),
            kelvin=int(data.get("colorTemInKelvin", 0) or 0),
        )

    # ------------------------------------------------------------ commands
    def turn(self, ip: str, on: bool) -> None:
        self.send_command(ip, "turn", {"value": 1 if on else 0})

    def brightness(self, ip: str, pct: int) -> None:
        self.send_command(ip, "brightness", {"value": max(1, min(100, int(pct)))})

    def color_rgb(self, ip: str, rgb: tuple[int, int, int]) -> None:
        r, g, b = rgb
        self.send_command(
            ip, "colorwc", {"color": {"r": r, "g": g, "b": b}, "colorTemInKelvin": 0}
        )

    def color_temp(self, ip: str, kelvin: int) -> None:
        self.send_command(
            ip,
            "colorwc",
            {"color": {"r": 0, "g": 0, "b": 0}, "colorTemInKelvin": int(kelvin)},
        )
