import asyncio, json
import pytest

@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield

class FakeGovee(asyncio.DatagramProtocol):
    """Simuliert ein H6159 auf 127.0.0.1 (Ports 4001/4003)."""
    turns = []
    state = {"onOff": 0, "brightness": 50, "color": {"r": 1, "g": 2, "b": 3}, "colorTemInKelvin": 0}
    def connection_made(self, t): self.t = t
    def datagram_received(self, d, a):
        m = json.loads(d)["msg"]; c = m["cmd"]; st = FakeGovee.state
        if c == "scan":
            self.t.sendto(json.dumps({"msg": {"cmd": "scan", "data": {"ip": "127.0.0.1", "device": "AA:BB:CC:DD:EE:FF:A5:EE", "sku": "H6159"}}}).encode(), (a[0], 4002))
        elif c == "devStatus":
            self.t.sendto(json.dumps({"msg": {"cmd": "devStatus", "data": st}}).encode(), (a[0], 4002))
        elif c == "turn": st["onOff"] = m["data"]["value"]; FakeGovee.turns.append(m["data"]["value"])
        elif c == "brightness": st["brightness"] = m["data"]["value"]
        elif c == "colorwc": st["color"] = m["data"]["color"]; st["colorTemInKelvin"] = m["data"]["colorTemInKelvin"]

@pytest.fixture
async def fake(socket_enabled):
    FakeGovee.turns.clear()
    FakeGovee.state.update({"onOff": 0, "brightness": 50, "color": {"r": 1, "g": 2, "b": 3}, "colorTemInKelvin": 0})
    loop = asyncio.get_running_loop()
    t1, _ = await loop.create_datagram_endpoint(FakeGovee, local_addr=("127.0.0.1", 4001))
    t3, _ = await loop.create_datagram_endpoint(FakeGovee, local_addr=("127.0.0.1", 4003))
    yield FakeGovee
    t1.close(); t3.close()
