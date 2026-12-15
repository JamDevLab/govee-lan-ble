#!/usr/bin/env python3
"""Govee test tool without Home Assistant (LAN + BLE).

LAN:  python3 govee_cli.py lan scan
      python3 govee_cli.py lan status 192.168.1.50
      python3 govee_cli.py lan on|off 192.168.1.50
      python3 govee_cli.py lan color 192.168.1.50 255 0 0
      python3 govee_cli.py lan bright 192.168.1.50 40
      python3 govee_cli.py lan ct 192.168.1.50 3000
BLE:  pip install bleak
      python3 govee_cli.py ble scan
      python3 govee_cli.py ble on|off  AA:BB:CC:DD:A5:EE
      python3 govee_cli.py ble color   AA:BB:CC:DD:A5:EE 255 0 0 [02|0d|15]
      python3 govee_cli.py ble bright  AA:BB:CC:DD:A5:EE 128
Note: stop Home Assistant and other Govee tools first (UDP port 4002).
"""
import asyncio, json, socket, sys

MCAST, SCAN, LISTEN, CMD = "239.255.255.250", 4001, 4002, 4003
WRITE = "00010203-0405-0607-0809-0a0b0c0d2b11"
NOTIFY = "00010203-0405-0607-0809-0a0b0c0d2b10"


def lan_sock():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    s.bind(("", LISTEN)); s.settimeout(1.0)
    return s


def send(s, target, cmd, data):
    s.sendto(json.dumps({"msg": {"cmd": cmd, "data": data}}).encode(), target)


def receive(s, seconds):
    import time
    end = time.time() + seconds
    while time.time() < end:
        try:
            d, a = s.recvfrom(4096); print(a[0], json.dumps(json.loads(d), indent=1))
        except socket.timeout:
            pass


def lan(args):
    s = lan_sock(); op = args[0]
    if op == "scan":
        send(s, (args[1] if len(args) > 1 else MCAST, SCAN), "scan", {"account_topic": "reserve"}); receive(s, 3); return
    ip = args[1]
    if op in ("on", "off"): send(s, (ip, CMD), "turn", {"value": int(op == "on")})
    elif op == "bright": send(s, (ip, CMD), "brightness", {"value": int(args[2])})
    elif op == "color": send(s, (ip, CMD), "colorwc", {"color": dict(zip("rgb", map(int, args[2:5]))), "colorTemInKelvin": 0})
    elif op == "ct": send(s, (ip, CMD), "colorwc", {"color": {"r": 0, "g": 0, "b": 0}, "colorTemInKelvin": int(args[2])})
    import time; time.sleep(0.5)
    send(s, (ip, CMD), "devStatus", {}); receive(s, 2)


def frame(p):
    p = bytearray(p) + bytes(19 - len(p)); c = 0
    for b in p: c ^= b
    return bytes(p + bytes([c]))


async def ble(args):
    from bleak import BleakClient, BleakScanner
    op = args[0]
    if op == "scan":
        for d in await BleakScanner.discover(5):
            if d.name and any(x in d.name.lower() for x in ("govee", "ihoment", "gbk", "minger")):
                print(d.address, d.name)
        return
    addr = args[1]
    async with BleakClient(addr) as c:
        try: await c.start_notify(NOTIFY, lambda _, d: print("RX", d.hex()))
        except Exception as e: print("kein Notify:", e)
        if op in ("on", "off"): p = [0x33, 0x01, int(op == "on")]
        elif op == "bright": p = [0x33, 0x04, int(args[2])]
        elif op == "color":
            r, g, b = map(int, args[2:5]); mode = args[5] if len(args) > 5 else "02"
            p = {"02": [0x33, 5, 2, r, g, b], "0d": [0x33, 5, 0x0D, r, g, b],
                 "15": [0x33, 5, 0x15, 1, r, g, b, 0, 0, 0, 0, 0, 0xFF, 0xFF]}[mode]
        elif op == "status": p = [0xAA, 0x01]
        print("TX", frame(p).hex()); await c.write_gatt_char(WRITE, frame(p), response=False)
        await c.write_gatt_char(WRITE, frame([0xAA, 0x01]), response=False); await asyncio.sleep(1.5)


if __name__ == "__main__":
    if len(sys.argv) < 3: print(__doc__); sys.exit(1)
    lan(sys.argv[2:]) if sys.argv[1] == "lan" else asyncio.run(ble(sys.argv[2:]))
