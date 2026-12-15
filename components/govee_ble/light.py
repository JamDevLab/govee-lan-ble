import esphome.codegen as cg
from esphome.components import ble_client, light
import esphome.config_validation as cv
from esphome.const import CONF_OUTPUT_ID

DEPENDENCIES = ["ble_client"]
AUTO_LOAD = ["light"]

CONF_COLOR_COMMAND = "color_command"
CONF_BRIGHTNESS_MAX = "brightness_max"  # old, replaced by brightness_scale
CONF_BRIGHTNESS_SCALE = "brightness_scale"
CONF_POWER_ON_DELAY = "power_on_delay"
CONF_IDLE_TIMEOUT = "idle_timeout"
CONF_KEEP_ALIVE_INTERVAL = "keep_alive_interval"
CONF_COMMAND_TIMEOUT = "command_timeout"

govee_ble_ns = cg.esphome_ns.namespace("govee_ble")
GoveeBleLight = govee_ble_ns.class_(
    "GoveeBleLight", light.LightOutput, ble_client.BLEClientNode, cg.Component
)

COLOR_COMMANDS = {"auto": 0x0D, "02": 0x02, "0d": 0x0D, "15": 0x15}

CONFIG_SCHEMA = (
    light.RGB_LIGHT_SCHEMA.extend(
        {
            cv.GenerateID(CONF_OUTPUT_ID): cv.declare_id(GoveeBleLight),
            cv.Optional(CONF_COLOR_COMMAND, default="0d"): cv.one_of(
                *COLOR_COMMANDS, lower=True
            ),
            # percent = 1..100 (default, H6159 with Wi-Fi), register = 6..254 (pure-BLE controllers)
            cv.Optional(CONF_BRIGHTNESS_SCALE): cv.one_of("register", "percent", lower=True),
            cv.Optional(CONF_BRIGHTNESS_MAX): cv.one_of(100, 255, int=True),
            # wait after power-on before the color is sent
            cv.Optional(CONF_POWER_ON_DELAY, default="300ms"): cv.positive_time_period_milliseconds,
            # 0s = keep the connection permanently
            cv.Optional(CONF_IDLE_TIMEOUT, default="60s"): cv.positive_time_period_milliseconds,
            cv.Optional(CONF_KEEP_ALIVE_INTERVAL, default="2s"): cv.positive_time_period_milliseconds,
            # how long a command is retried before it is dropped
            cv.Optional(CONF_COMMAND_TIMEOUT, default="30s"): cv.positive_time_period_milliseconds,
            cv.Optional("default_transition_length", default="0s"): cv.positive_time_period_milliseconds,
        }
    )
    .extend(cv.COMPONENT_SCHEMA)
    .extend(ble_client.BLE_CLIENT_SCHEMA)
)


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_OUTPUT_ID])
    await cg.register_component(var, config)
    await light.register_light(var, config)
    await ble_client.register_ble_node(var, config)
    cg.add(var.set_color_command(COLOR_COMMANDS[config[CONF_COLOR_COMMAND]]))
    cg.add(var.set_auto_color(config[CONF_COLOR_COMMAND] == "auto"))
    scale = config.get(CONF_BRIGHTNESS_SCALE)
    if scale is None:
        scale = "register" if config.get(CONF_BRIGHTNESS_MAX) == 255 else "percent"
    cg.add(var.set_brightness_register(scale == "register"))
    cg.add(var.set_power_on_delay(config[CONF_POWER_ON_DELAY]))
    cg.add(var.set_idle_timeout(config[CONF_IDLE_TIMEOUT]))
    cg.add(var.set_keep_alive_interval(config[CONF_KEEP_ALIVE_INTERVAL]))
    cg.add(var.set_command_timeout(config[CONF_COMMAND_TIMEOUT]))
