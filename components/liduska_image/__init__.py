import esphome.codegen as cg
from esphome.components import web_server_base
from esphome.components.web_server_base import CONF_WEB_SERVER_BASE_ID
import esphome.config_validation as cv
from esphome.const import CONF_ID

AUTO_LOAD = ["web_server_base"]
DEPENDENCIES = ["display"]

CONF_MAX_FRAMES = "max_frames"
CONF_HEAP_RESERVE = "heap_reserve"
CONF_MAX_STATIC_SECONDS = "max_static_seconds"

liduska_image_ns = cg.esphome_ns.namespace("liduska_image")
LiduskaImage = liduska_image_ns.class_("LiduskaImage", cg.Component)

CONFIG_SCHEMA = cv.Schema(
    {
        cv.GenerateID(): cv.declare_id(LiduskaImage),
        cv.GenerateID(CONF_WEB_SERVER_BASE_ID): cv.use_id(web_server_base.WebServerBase),
        # Each 128x64 frame takes 1 KiB of RAM
        cv.Optional(CONF_MAX_FRAMES, default=48): cv.int_range(min=1, max=200),
        # Heap that must stay free after an upload, for wifi and the web server
        cv.Optional(CONF_HEAP_RESERVE, default=40000): cv.int_range(min=8000),
        # Burn-in protection: a still picture, or the held last frame of a play-once
        # animation, is dropped after this long; 0 = no limit
        cv.Optional(CONF_MAX_STATIC_SECONDS, default=600): cv.int_range(min=0),
    }
).extend(cv.COMPONENT_SCHEMA)


async def to_code(config):
    base = await cg.get_variable(config[CONF_WEB_SERVER_BASE_ID])
    var = cg.new_Pvariable(config[CONF_ID], base)
    await cg.register_component(var, config)
    cg.add(var.set_max_frames(config[CONF_MAX_FRAMES]))
    cg.add(var.set_heap_reserve(config[CONF_HEAP_RESERVE]))
    cg.add(var.set_max_static_seconds(config[CONF_MAX_STATIC_SECONDS]))
