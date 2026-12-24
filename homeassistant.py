# homeassistant.py - what the clock offers in Home Assistant (ha_link.py does
# the talking):
#
#   light    on/off, brightness, colour 1, patterns as "effects"
#   selects  Pattern, Display (clock / timer / stopwatch)
#   switches Night mode, Cycle mode, Stopwatch
#   numbers  Speed, Cycle interval, Timer minutes
#   buttons  Start / Pause / Cancel timer        sensor  Timer
#   scenes   "Clock timer 5 minutes" etc., to start one by voice, and one per
#            favourite: "Clock Movie Night". With an own name that comes first:
#            "Kitchen Clock Movie Night"
#   update   Firmware

import json
import naming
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
NAME["piece_fade"] = "Colour shuffle"
KEY = {NAME[k]: k for k in NAME}


class HomeAssistant(HaLink):
    BASE = "rgbclock"

    def __init__(self, app, wifi, updater=None):
        super().__init__(wifi, updater)
        self.app = app

    def values(self):
        a = self.app
        s = a.look()
        c = a.settings["cycle"]
        r, g, b = hex_to_rgb(s["color1"])
        return {"state": "ON" if s["on"] else "OFF",
                "brightness": s["brightness"],
                "color_mode": "rgb",
                "color": {"r": r, "g": g, "b": b},
                "effect": NAME[s["pattern"]],
                "pattern": NAME[s["pattern"]],
                "mode": MODES.get(a.mode, "None"),
                "speed": s["speed"],
                "night": "ON" if a.live is not None else "OFF",
                "cycle": "ON" if c["enabled"] else "OFF",
                "cycle_minutes": c["minutes"],
                "timer_minutes": max(1, (a.timer.duration_ms + 59999) // 60000),
                "timer_state": a.timer.state(),
                "stopwatch": "ON" if a.stopwatch.running else "OFF"}

    def entities(self):
        yield "light", "light", {
            "name": None, "schema": "json", "brightness": True,
            "brightness_scale": 100, "supported_color_modes": ["rgb"],
            "effect": True, "effect_list": [NAME[k] for k in PATTERN_KEYS],
            "flash": False, "transition": False, "icon": "mdi:clock-digital"}
        yield "select", "pattern", {"name": "Pattern", "icon": "mdi:palette",
                                    "options": [NAME[k] for k in PATTERN_KEYS]}
        yield "select", "mode", {"name": "Display", "icon": "mdi:monitor-dashboard",
                                 "options": ["Clock", "Timer", "Stopwatch"]}
        yield "number", "speed", {"name": "Speed", "min": 1, "max": 10, "step": 1,
                                  "icon": "mdi:speedometer"}
        yield "switch", "night", {"name": "Night mode", "icon": "mdi:weather-night"}
        yield "switch", "cycle", {"name": "Cycle mode", "icon": "mdi:autorenew"}
        yield "number", "cycle_minutes", {
            "name": "Cycle interval", "min": 1, "max": 1440, "step": 1, "mode": "box",
            "unit_of_measurement": "min", "icon": "mdi:timer-sync-outline"}
        yield "number", "timer_minutes", {
            "name": "Timer minutes", "min": 1, "max": 99, "step": 1, "mode": "box",
            "unit_of_measurement": "min", "icon": "mdi:timer-cog-outline"}
        yield "button", "timer_start", {"name": "Start timer", "icon": "mdi:timer-play-outline"}
        yield "button", "timer_pause", {"name": "Pause timer", "icon": "mdi:timer-pause-outline"}
        yield "button", "timer_cancel", {"name": "Cancel timer", "icon": "mdi:timer-remove-outline"}
        yield "sensor", "timer_state", {"name": "Timer", "icon": "mdi:timer-outline"}
        yield "switch", "stopwatch", {"name": "Stopwatch", "icon": "mdi:timer-outline"}

    def extras_version(self):
        return self.app.fav_ver + 1

    def extras(self):
        # No "device" here: Home Assistant would put its name in front.
        me = naming.name() if naming.custom() else "Clock"
        for m in TIMER_PRESETS:
            yield "scene", "timer%d" % m, {
                "name": "%s timer %d minute%s" % (me, m, "" if m == 1 else "s"),
                "unique_id": "%s_timer%d" % (self.id, m),
                "command_topic": self.id + "/timer_preset/set", "payload_on": str(m),
                "availability_topic": self.status_topic, "icon": "mdi:timer-outline"}

        # One per favourite. None removes unused ones, also those deleted while
        # Home Assistant was unreachable.
        favs = {f["id"]: f["name"] for f in self.app.settings["favorites"]}
        for i in range(1, max([self.app.MAX_FAVORITES] + list(favs)) + 1):
            yield "scene", "fav%d" % i, {
                "name": me + " " + favs[i], "unique_id": "%s_fav%d" % (self.id, i),
                "command_topic": self.id + "/favorite/set", "payload_on": str(i),
                "availability_topic": self.status_topic,
                "icon": "mdi:star"} if i in favs else None

    def command(self, what, payload):
        app = self.app
        if what == "light":
            d = json.loads(payload)
            c = {}
            if "state" in d:
                c["on"] = d["state"] == "ON"
            if "brightness" in d:
                c["brightness"] = d["brightness"]
            if d.get("effect") in KEY:
                c["pattern"] = KEY[d["effect"]]
            col = d.get("color")
            if isinstance(col, dict):
                c["color1"] = "#%02x%02x%02x" % tuple(
                    max(0, min(255, int(col[k]))) for k in ("r", "g", "b"))
            app.pick_color(c)
        elif what == "pattern":
            app.update({"pattern": KEY[payload]})
        elif what == "mode":
            app.set_mode(MODE_KEY[payload])
        elif what == "speed":
            app.update({"speed": int(float(payload))})
        elif what == "night":
            app.set_night({"active": payload == "ON"})
        elif what == "cycle":
            err = app.set_cycle({"enabled": payload == "ON"})
            if err:
                print("[ha] cycle:", err)
        elif what == "cycle_minutes":
            app.set_cycle({"minutes": payload})
        elif what == "favorite":
            if app.favorite({"action": "apply", "id": int(payload)}) is None:
                app.update({"on": True})
        elif what == "timer_minutes":
            app.timer_action({"action": "set", "seconds": int(float(payload)) * 60})
        elif what in ("timer_start", "timer_pause", "timer_cancel"):
            app.timer_action({"action": what[6:]})
        elif what == "timer_preset":
            app.update({"on": True})
            app.timer_action({"action": "start", "seconds": int(payload) * 60})
        elif what == "stopwatch":
            app.stopwatch_action({"action": "start" if payload == "ON" else "stop"})
