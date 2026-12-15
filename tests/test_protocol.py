import json
from pathlib import Path

from custom_components.govee_local_lan_ble.ble import build_frame

VECTORS = json.loads((Path(__file__).parent.parent / "protocol" / "vectors.json").read_text())


def test_frames_match_vectors():
    for v in VECTORS:
        assert build_frame(bytes.fromhex(v["payload"])).hex() == v["frame"], v["name"]


def test_frame_is_20_bytes_with_xor_checksum():
    for v in VECTORS:
        frame = bytes.fromhex(v["frame"])
        assert len(frame) == 20
        x = 0
        for b in frame[:19]:
            x ^= b
        assert frame[19] == x
