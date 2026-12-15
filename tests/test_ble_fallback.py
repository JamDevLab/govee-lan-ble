from unittest.mock import AsyncMock, patch
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from custom_components.govee_local_lan_ble.const import DOMAIN
from custom_components.govee_local_lan_ble.ble import BleState

async def test_lan_offline_uses_ble(hass, socket_enabled):
    entry = MockConfigEntry(domain=DOMAIN, unique_id="H6159_A5EE", title="H6159_A5EE",
        data={"host": "127.0.0.9", "device_id": "X", "sku": "H6159", "ble_address": "AA:BB:CC:DD:A5:EE"})
    entry.add_to_hass(hass)
    base = "custom_components.govee_local_lan_ble.ble.GoveeBleClient"
    with patch(f"{base}.query_state", AsyncMock(return_value=BleState(True, 128))), \
         patch(f"{base}.turn", AsyncMock()) as turn, \
         patch(f"{base}.color_rgb", AsyncMock()) as rgb, \
         patch(f"{base}.brightness", AsyncMock()) as br, \
         patch("custom_components.govee_local_lan_ble.lan.GoveeLanHub.async_scan", AsyncMock(return_value=[])):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert hass.states.get("sensor.h6159_a5ee_connection").state == "ble"
        assert hass.states.get("light.h6159_a5ee").state == "on"
        await hass.services.async_call("light", "turn_on", {"entity_id": "light.h6159_a5ee", "rgb_color": [255, 0, 0], "brightness": 255}, blocking=True)
        turn.assert_awaited_with(True); rgb.assert_awaited_with((255, 0, 0)); br.assert_awaited_with(100)
        assert await hass.config_entries.async_unload(entry.entry_id)
