from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.update_coordinator import UpdateFailed
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.govee_local_lan_ble.config_flow import GoveeLocalLanBleConfigFlow
from custom_components.govee_local_lan_ble.const import DOMAIN
from custom_components.govee_local_lan_ble.coordinator import GoveeCoordinator, GoveeState
from custom_components.govee_local_lan_ble.lan import LanDeviceInfo, LanState


@pytest.mark.parametrize(("device_id", "host"), [("AA:BB:CC:DD:EE:FF:A5:EE", "192.0.2.1"), ("AA:BB:CC:DD:EE:FF:11:22", None)])
async def test_discovery_pairs_only_the_same_strip(hass, device_id, host):
    flow = GoveeLocalLanBleConfigFlow()
    flow.hass = hass
    flow._ble = SimpleNamespace(name="ihoment_H6159_A5EE", address="AA:BB:CC:DD:A5:EE")
    lan = LanDeviceInfo(ip="192.0.2.1", device_id=device_id, sku="H6159")
    with patch.object(flow, "_scan", AsyncMock(return_value=[lan])), \
         patch.object(flow, "_create", AsyncMock()):
        await flow.async_step_bluetooth_confirm({})
    assert (flow._lan.ip if flow._lan else None) == host


async def test_ble_only_skips_the_lan_scan(hass):
    with patch.object(GoveeLocalLanBleConfigFlow, "_scan", AsyncMock()) as scan, \
         patch.object(GoveeLocalLanBleConfigFlow, "_ble_candidates", return_value={}):
        r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {"ble_only": True})
    assert r["type"] is FlowResultType.FORM and r["step_id"] == "ble"
    scan.assert_not_awaited()


async def test_one_lost_answer_keeps_the_state(hass):
    entry = MockConfigEntry(domain=DOMAIN, data={"host": "192.0.2.1", "ble_address": "AA:BB:CC:DD:A5:EE"})
    hub = SimpleNamespace(async_status=AsyncMock(side_effect=TimeoutError))
    coordinator = GoveeCoordinator(hass, entry, hub)
    coordinator.data = GoveeState(on=True, transport="lan")
    with patch.object(coordinator.ble, "query_state", AsyncMock(side_effect=TimeoutError)):
        assert (await coordinator._async_update_data()).on
        with pytest.raises(UpdateFailed):
            await coordinator._async_update_data()


@pytest.mark.parametrize(("brightness", "repeats"), [(79, 0), (30, 1)])
async def test_lost_brightness_is_sent_again(hass, brightness, repeats):
    entry = MockConfigEntry(domain=DOMAIN, data={"host": "192.0.2.1", "ble_address": "AA:BB:CC:DD:A5:EE"})
    hub = SimpleNamespace(async_status=AsyncMock(return_value=LanState(True, brightness, (0, 0, 0), 4000)))
    coordinator = GoveeCoordinator(hass, entry, hub)
    coordinator.data = GoveeState(on=True, transport="lan")
    cmd = {"on": True, "brightness_pct": 80, "rgb": None, "kelvin": 4000}
    with patch("custom_components.govee_local_lan_ble.coordinator.VERIFY_DELAY", 0), \
         patch.object(coordinator, "_send_lan") as lan, patch.object(coordinator, "_send_ble", AsyncMock()) as ble:
        await coordinator._verify(coordinator._cmd_seq, cmd)
    assert lan.call_count == repeats
    ble.assert_not_awaited()
