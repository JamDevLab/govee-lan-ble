from unittest.mock import patch
import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from custom_components.govee_local_lan_ble.const import DOMAIN

pytestmark = pytest.mark.enable_socket

@pytest.fixture(autouse=True)
def no_bt():
    with patch("custom_components.govee_local_lan_ble.config_flow.bluetooth.async_discovered_service_info", return_value=[]):
        yield

async def test_flow_and_light(hass, fake, socket_enabled):
    fake_device = fake.state
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert r["type"] is FlowResultType.FORM and r["step_id"] == "user"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"host": "127.0.0.1"})
    assert r["step_id"] == "ble"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"ble_address": "none"})
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    assert r["title"] == "H6159_A5EE"
    await hass.async_block_till_done()

    st = hass.states.get("light.h6159_a5ee")
    assert st is not None and st.state == "off", st
    assert hass.states.get("sensor.h6159_a5ee_connection").state == "lan"

    await hass.services.async_call("light", "turn_on", {"entity_id": "light.h6159_a5ee", "rgb_color": [10, 20, 30], "brightness": 128}, blocking=True)
    await hass.async_block_till_done()
    import asyncio; await asyncio.sleep(0.2)
    assert fake_device["onOff"] == 1 and fake_device["color"] == {"r": 10, "g": 20, "b": 30}
    assert fake_device["brightness"] == 50
    st = hass.states.get("light.h6159_a5ee")
    assert st.state == "on" and st.attributes["rgb_color"] == (10, 20, 30)

    await hass.services.async_call("light", "turn_on", {"entity_id": "light.h6159_a5ee", "color_temp_kelvin": 4000}, blocking=True)
    await asyncio.sleep(0.2)
    assert fake_device["colorTemInKelvin"] == 4000

    await hass.services.async_call("light", "turn_off", {"entity_id": "light.h6159_a5ee"}, blocking=True)
    await asyncio.sleep(0.2)
    assert fake_device["onOff"] == 0

    # Options-Flow
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    r = await hass.config_entries.options.async_init(entry.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"transport": "auto", "ble_color_mode": "15", "ble_brightness_max": "100", "poll_interval": 15})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["ble_brightness_max"] == 100

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
