import asyncio
from unittest.mock import AsyncMock, patch
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from custom_components.govee_local_lan_ble.const import DOMAIN
import custom_components.govee_local_lan_ble.coordinator as coord

BASE = "custom_components.govee_local_lan_ble.ble.GoveeBleClient"
L, S, M = "light.h6159_a5ee", "sensor.h6159_a5ee_connection", "select.h6159_a5ee_connection_mode"


@pytest.fixture
async def entry(hass, fake):
    coord.VERIFY_DELAY = 0.3
    e = MockConfigEntry(domain=DOMAIN, unique_id="H6159_A5EE", title="H6159_A5EE",
        data={"host": "127.0.0.1", "device_id": "AA:BB:CC:DD:EE:FF:A5:EE", "sku": "H6159", "ble_address": "AA:BB:CC:DD:A5:EE"})
    e.add_to_hass(hass)
    yield e


async def test_double_click_sends_exactly_two(hass, entry, fake):
    with patch(f"{BASE}.turn", AsyncMock()) as ble_turn, patch(f"{BASE}.query_state", AsyncMock()):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        await hass.services.async_call("light", "turn_on", {"entity_id": L}, blocking=True)
        await hass.services.async_call("light", "turn_off", {"entity_id": L}, blocking=True)
        await asyncio.sleep(1.5)
        await hass.async_block_till_done()
        assert fake.turns == [1, 0], fake.turns
        ble_turn.assert_not_awaited()
        assert hass.states.get(S).state == "lan"
        assert hass.states.get(L).state == "off"
        await hass.config_entries.async_unload(entry.entry_id)


async def test_select_mode(hass, entry, fake):
    with patch(f"{BASE}.turn", AsyncMock()) as ble_turn, patch(f"{BASE}.query_state", AsyncMock(return_value=coord.GoveeBleClient and __import__("custom_components.govee_local_lan_ble.ble", fromlist=["BleState"]).BleState(False, None))), \
         patch(f"{BASE}.async_disconnect", AsyncMock()):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        st = hass.states.get(M)
        assert st.state == "auto" and st.attributes["options"] == ["auto", "lan", "ble"]

        await hass.services.async_call("select", "select_option", {"entity_id": M, "option": "ble"}, blocking=True)
        await hass.async_block_till_done()
        assert entry.state.name == "LOADED" and entry.options["transport"] == "ble"
        await hass.services.async_call("light", "turn_on", {"entity_id": L}, blocking=True)
        ble_turn.assert_awaited_with(True)
        assert fake.turns == []
        assert hass.states.get(S).state == "ble"

        await hass.services.async_call("select", "select_option", {"entity_id": M, "option": "lan"}, blocking=True)
        await hass.services.async_call("light", "turn_on", {"entity_id": L}, blocking=True)
        await asyncio.sleep(0.2)
        assert fake.turns == [1] and hass.states.get(S).state == "lan"
        await hass.config_entries.async_unload(entry.entry_id)
