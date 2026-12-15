"""Constants for Govee Local LAN BLE."""
from __future__ import annotations

DOMAIN = "govee_local_lan_ble"

# --- LAN API -----------------------------------------------------------
MULTICAST_ADDR = "239.255.255.250"
SCAN_PORT = 4001      # HA -> device (multicast/unicast "scan")
LISTEN_PORT = 4002    # device -> HA (all replies)
COMMAND_PORT = 4003   # HA -> device (control commands, devStatus)

# --- BLE ---------------------------------------------------------------
BLE_WRITE_UUID = "00010203-0405-0607-0809-0a0b0c0d2b11"
BLE_NOTIFY_UUID = "00010203-0405-0607-0809-0a0b0c0d2b10"

BLE_COLOR_MODE_2 = "02"       # 33 05 02 R G B  (pure-BLE controllers, e.g. H6159 HW 1.00.xx)
BLE_COLOR_MODE_1501 = "0d"    # 33 05 0D R G B 00 00 ...  (H6159 with Wi-Fi, Govee app goodsType 40)
BLE_COLOR_MODE_SEG = "15"     # 33 05 15 01 R G B ... FF FF (segmented/RGBIC)
BLE_COLOR_MODES = [BLE_COLOR_MODE_1501, BLE_COLOR_MODE_2, BLE_COLOR_MODE_SEG]

# --- Config / Options --------------------------------------------------
CONF_DEVICE_ID = "device_id"
CONF_SKU = "sku"
CONF_BLE_ADDRESS = "ble_address"
CONF_TRANSPORT = "transport"
CONF_BLE_COLOR_MODE = "ble_color_mode"
CONF_BLE_BRIGHTNESS_MAX = "ble_brightness_max"
CONF_POLL_INTERVAL = "poll_interval"

TRANSPORT_AUTO = "auto"       # LAN bevorzugt, BLE als Fallback
TRANSPORT_LAN = "lan"
TRANSPORT_BLE = "ble"
TRANSPORTS = [TRANSPORT_AUTO, TRANSPORT_LAN, TRANSPORT_BLE]

DEFAULT_TRANSPORT = TRANSPORT_AUTO
DEFAULT_BLE_COLOR_MODE = BLE_COLOR_MODE_1501
DEFAULT_BLE_BRIGHTNESS_MAX = 100  # H6159 with Wi-Fi: brightness in percent
DEFAULT_POLL_INTERVAL = 10

MIN_KELVIN = 2000
MAX_KELVIN = 9000

# After this many failed devStatus queries LAN counts as offline
LAN_MAX_FAILURES = 2
