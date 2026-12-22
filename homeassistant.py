# homeassistant.py - what the clock offers in Home Assistant (ha_link.py does
# the talking):
#
#   light    on/off, brightness, colour 1, patterns as "effects"
#   select   Display (clock / timer / stopwatch)
#   numbers  Speed, Timer minutes      switches  Night dimming, Stopwatch
#   buttons  Start / Pause / Cancel timer        sensor  Timer
#   scenes   "Clock timer 5 minutes" etc., to start one by voice
#   update   Firmware

import json
from display import PATTERN_KEYS
from ha_link import HaLink
from settings import hex_to_rgb

MODES = {"clock": "Clock", "timer": "Timer", "stopwatch": "Stopwatch"}
MODE_KEY = {MODES[k]: k for k in MODES}
TIMER_PRESETS = (1, 3, 5, 10, 15, 20, 30, 45, 60)


def _pattern_name(key):
    n = key.replace("_", " ")
    return n[0].upper() + n[1:]


NAME = {k: _pattern_name(k) for k in PATTERN_KEYS}
KEY = {NAME[k]: k for k in NAME}


class HomeAssistant(HaLink):
    BASE = "rgbclock"
    NAME = "RGB Clock"

    def __init__(self, app, wifi, updater=None):
        super().__init__(wifi, updater)
        self.app = app

    def values(self):
        a = self.app
        s = a.settings
        r, g, b = hex_to_rgb(s["color1"])
        return {"state": "ON" if a.power else "OFF",
                "brightness": s["brightness"],
                "color_mode": "rgb",
                "color": {"r": r, "g": g, "b": b},
                "effect": NAME.get(s["color_mode"]),
                "mode": MODES.get(a.mode, "None"),
                "speed": s.get("speed", 5),
                "night": "ON" if s.get("night_enabled") else "OFF",
                "timer_minutes": max(1, (a.timer.duration_ms + 59999) // 60000),
                "timer_state": a.timer.state(),
                "stopwatch": "ON" if a.stopwatch.running else "OFF"}

    def entities(self):
        yield "light", "light", {
            "name": None, "schema": "json", "brightness": True,
            "brightness_scale": 100, "supported_color_modes": ["rgb"],
            "effect": True, "effect_list": [NAME[k] for k in PATTERN_KEYS],
            "flash": False, "transition": False, "icon": "mdi:clock-digital"}
        yield "select", "mode", {"name": "Display", "icon": "mdi:monitor-dashboard",
                                 "options": ["Clock", "Timer", "Stopwatch"]}
        yield "number", "speed", {"name": "Speed", "min": 1, "max": 10, "step": 1,
                                  "icon": "mdi:speedometer"}
        yield "switch", "night", {"name": "Night dimming", "icon": "mdi:weather-night"}
        yield "number", "timer_minutes", {
            "name": "Timer minutes", "min": 1, "max": 99, "step": 1, "mode": "box",
            "unit_of_measurement": "min", "icon": "mdi:timer-cog-outline"}
        yield "button", "timer_start", {"name": "Start timer", "icon": "mdi:timer-play-outline"}
        yield "button", "timer_pause", {"name": "Pause timer", "icon": "mdi:timer-pause-outline"}
        yield "button", "timer_cancel", {"name": "Cancel timer", "icon": "mdi:timer-remove-outline"}
        yield "sensor", "timer_state", {"name": "Timer", "icon": "mdi:timer-outline"}
        yield "switch", "stopwatch", {"name": "Stopwatch", "icon": "mdi:timer-outline"}

    def extras_version(self):
        return 1

    def extras(self):
        # No "device" here: Home Assistant would put its name in front.
        for m in TIMER_PRESETS:
            yield "scene", "timer%d" % m, {
                "name": "Clock timer %d minute%s" % (m, "" if m == 1 else "s"),
                "unique_id": "%s_timer%d" % (self.id, m),
                "command_topic": self.BASE + "/timer_preset/set", "payload_on": str(m),
                "availability_topic": self.status_topic, "icon": "mdi:timer-outline"}

    def command(self, what, payload):
        do = self.app.apply_control
        if what == "light":
            d = json.loads(payload)
            c = {}
            if "state" in d:
                c["power"] = d["state"] == "ON"
            if "brightness" in d:
                c["brightness"] = d["brightness"]
            if d.get("effect") in KEY:
                c["pattern"] = KEY[d["effect"]]
            col = d.get("color")
            if isinstance(col, dict):       # colour-less patterns go solid by themselves
                c["color1"] = "#%02x%02x%02x" % tuple(
                    max(0, min(255, int(col[k]))) for k in ("r", "g", "b"))
            do(c)
        elif what == "mode":
            do({"mode": MODE_KEY[payload]})
        elif what == "speed":
            do({"speed": int(float(payload))})
        elif what == "night":
            do({"night_enabled": payload == "ON"})
        elif what == "timer_minutes":
            do({"timer": {"action": "set", "seconds": int(float(payload)) * 60}})
        elif what in ("timer_start", "timer_pause", "timer_cancel"):
            do({"timer": {"action": what[6:]}})
        elif what == "timer_preset":
            do({"power": True, "timer": {"action": "start", "seconds": int(payload) * 60}})
        elif what == "stopwatch":
            do({"stopwatch": {"action": "start" if payload == "ON" else "stop"}})
