# settings.py - user preferences persisted to flash as JSON.

import json

SETTINGS_FILE = "settings.json"
WIFI_FILE = "wifi.json"
MQTT_FILE = "mqtt.json"

DEFAULTS = {
    "tz": "US/Eastern",
    "hour_format": 12,          # 12 or 24
    "leading_zero": False,      # 12h mode: show "09:41" instead of " 9:41"
    "colon_blink": True,
    "color_mode": "solid",      # pattern key, see display.PATTERNS
    "speed": 5,                 # animation speed 1..10
    "color1": "#ff5a00",
    "color2": "#0050ff",
    "gradient_dir": "horizontal",   # horizontal | vertical
    "brightness": 40,           # 1..100 %  (daytime / normal brightness)
    # Night dimming: between night_start and night_end (local time) the clock
    # uses night_brightness instead (never brighter than the normal value).
    "night_enabled": True,
    "night_start": "22:00",
    "night_end": "07:00",
    "night_brightness": 20,     # 1..100 %
}


def _read_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _write_json(path, data):
    # Write a new file, then swap it in: losing power half-way through can't
    # wipe the saved settings.
    import os
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
    try:
        os.rename(tmp, path)
    except OSError:             # desktop Windows won't rename over a file
        os.remove(path)
        os.rename(tmp, path)


def load():
    s = dict(DEFAULTS)
    saved = _read_json(SETTINGS_FILE)
    if isinstance(saved, dict):
        for k in DEFAULTS:
            if k in saved:
                s[k] = saved[k]
    return s


def save(s):
    _write_json(SETTINGS_FILE, s)


def load_wifi():
    """(ssid, password) or None."""
    w = _read_json(WIFI_FILE)
    if isinstance(w, dict) and w.get("ssid"):
        return w["ssid"], w.get("password", "")
    return None


def save_wifi(ssid, password):
    _write_json(WIFI_FILE, {"ssid": ssid, "password": password})


def forget_wifi():
    import os
    try:
        os.remove(WIFI_FILE)
    except OSError:
        pass


def load_mqtt():
    """Home Assistant's MQTT broker {host, port, user, password} or None."""
    m = _read_json(MQTT_FILE)
    if isinstance(m, dict) and m.get("host"):
        return {"host": m["host"], "port": m.get("port", 1883),
                "user": m.get("user", ""), "password": m.get("password", "")}
    return None


def save_mqtt(m):
    _write_json(MQTT_FILE, m or {})


def hex_to_rgb(h):
    h = h.lstrip("#")
    if len(h) != 6:
        return (255, 255, 255)
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except ValueError:
        return (255, 255, 255)
