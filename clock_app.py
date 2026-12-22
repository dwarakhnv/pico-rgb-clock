# clock_app.py - what to show: clock, timer, stopwatch and status messages.

import config
import timekeeping
from timekeeping import ticks_ms, ticks_diff, ticks_add

MAX_SECONDS = 99 * 60 + 59      # MM:SS display limit

# Patterns that don't use colour 1 - setting a colour switches these to solid.
COLOR_IGNORING_PATTERNS = ("rainbow", "rainbow_vertical", "rainbow_digits",
                           "color_cycle", "fire")


def _mmss(seconds):
    seconds = max(0, min(MAX_SECONDS, seconds))
    return "%02d%02d" % (seconds // 60, seconds % 60)


class Timer:
    def __init__(self):
        self.duration_ms = 5 * 60 * 1000
        self.remaining_ms = self.duration_ms
        self.running = False
        self.finished_at = None
        self._end = 0

    def set(self, seconds):
        self.duration_ms = max(1, min(MAX_SECONDS, int(seconds))) * 1000
        self.reset()

    def start(self):
        if self.running:
            return
        if self.remaining_ms <= 0:
            self.remaining_ms = self.duration_ms
        self._end = ticks_add(ticks_ms(), self.remaining_ms)
        self.running = True
        self.finished_at = None

    def pause(self):
        if self.running:
            self.remaining_ms = max(0, ticks_diff(self._end, ticks_ms()))
            self.running = False

    def reset(self):
        self.running = False
        self.remaining_ms = self.duration_ms
        self.finished_at = None

    def adjust(self, seconds):
        """Add (or with a negative value, remove) time from the timer."""
        d = int(seconds) * 1000
        top = MAX_SECONDS * 1000
        if self.running:
            now = ticks_ms()
            r = max(1000, min(top, ticks_diff(self._end, now) + d))
            self._end = ticks_add(now, r)
        elif self.finished_at is None:
            ready = self.remaining_ms == self.duration_ms
            self.remaining_ms = max(1000, min(top, self.remaining_ms + d))
            if ready:
                self.duration_ms = self.remaining_ms

    def remaining(self, now):
        if self.running:
            r = ticks_diff(self._end, now)
            if r <= 0:
                self.running = False
                self.remaining_ms = 0
                self.finished_at = now
                return 0
            return r
        return self.remaining_ms

    def state(self):
        if self.running:
            return "running"
        if self.finished_at is not None:
            return "finished"
        if self.remaining_ms != self.duration_ms:
            return "paused"
        return "ready"


class Stopwatch:
    def __init__(self):
        self.elapsed_ms = 0
        self.running = False
        self._start = 0

    def start(self):
        if not self.running:
            self._start = ticks_ms()
            self.running = True

    def stop(self):
        if self.running:
            self.elapsed_ms += ticks_diff(ticks_ms(), self._start)
            self.running = False

    def reset(self):
        self.running = False
        self.elapsed_ms = 0

    def elapsed(self, now):
        if self.running:
            return self.elapsed_ms + ticks_diff(now, self._start)
        return self.elapsed_ms

    def state(self):
        if self.running:
            return "running"
        return "paused" if self.elapsed_ms else "ready"


class ClockApp:
    MODES = ("clock", "timer", "stopwatch", "playground")

    def __init__(self, display, settings):
        self.display = display
        self.settings = settings
        self.mode = "clock"
        self.timer = Timer()
        self.stopwatch = Stopwatch()
        self.status = None              # persistent text, e.g. " AP "
        self._flash = []                # queue of (text, duration_ms)
        self._flash_until = None
        self._last = None
        self.booting = False            # rainbow "8888" while starting up
        self.paint = {}                 # playground: segment id -> paint
        self._paint_items = []
        self._paint_animated = False
        self._paint_ver = 0
        self.power = True               # False = display off (Home Assistant "off")
        self.wifi = None                # set by main.py once booted
        self.ha = None
        self.updater = None
        self._shown_ip = None
        self._dirty_at = None           # unsaved changes since
        self.night = False              # True while night dimming is active
        self._night_sec = None          # last second the night check ran
        display.apply_settings(settings)
        self._update_night(force=True)

    def tick_wifi(self):
        """" AP " while waiting to be set up, and the address when WiFi joins.
        Once the clock knows the time, a WiFi drop-out never hides it."""
        w = self.wifi
        if w is None:
            return
        self.status = " AP " if w.state == "setup" and not timekeeping.synced else None
        if w.ip and w.ip != self._shown_ip:
            self._shown_ip = w.ip
            self.flash("IP  ", 1000)
            self.flash("%4s" % w.ip.split(".")[-1], 3000)

    # ------------------------------------------------------------ control
    def save_if_due(self):
        """Batch quick changes (a dragged slider) into one flash write."""
        if self._dirty_at is not None and ticks_diff(ticks_ms(), self._dirty_at) > 3000:
            self.flush()

    def flush(self):
        if self._dirty_at is not None:
            import settings as settings_mod
            self._dirty_at = None
            settings_mod.save(self.settings)

    def update_settings(self, s):
        self.settings = s
        self.display.apply_settings(s)
        self._update_night(force=True)
        self._last = None               # force redraw

    # ------------------------------------------------------------ night dimming
    @staticmethod
    def _minutes(hhmm, default):
        try:
            h, m = hhmm.split(":")
            h, m = int(h), int(m)
            if 0 <= h < 24 and 0 <= m < 60:
                return h * 60 + m
        except (ValueError, AttributeError):
            pass
        return default

    def is_night_time(self):
        s = self.settings
        if not s.get("night_enabled") or not timekeeping.synced:
            return False
        start = self._minutes(s.get("night_start"), 22 * 60)
        end = self._minutes(s.get("night_end"), 7 * 60)
        if start == end:
            return False
        h, m, _ = timekeeping.local_hms(s["tz"])
        now = h * 60 + m
        if start < end:                     # e.g. 01:00 -> 06:00
            return start <= now < end
        return now >= start or now < end    # crosses midnight, e.g. 22:00 -> 07:00

    def effective_brightness(self):
        s = self.settings
        b = int(s["brightness"])
        if self.night:
            b = min(b, int(s.get("night_brightness", 20)))
        return b

    def _update_night(self, now=None, force=False):
        """Called from render(); re-checks the clock at most once a second."""
        sec = (ticks_ms() if now is None else now) // 1000
        if not force and sec == self._night_sec:
            return
        self._night_sec = sec
        self.night = self.is_night_time()
        b = self.effective_brightness()
        if b != self.display.brightness:
            self.display.set_brightness(b)
            self._last = None

    def set_mode(self, mode):
        if mode in self.MODES:
            self.mode = mode
            self._last = None

    def set_paint(self, paint):
        """Playground: paint is {segment id: "#rrggbb" or pattern key}."""
        from settings import hex_to_rgb
        lay = self.display.layout
        clean, items, anim = {}, [], False
        for sid, val in paint.items():
            leds = lay.leds_by_id(sid)
            if not leds or not isinstance(val, str):
                continue
            if val.startswith("#") and len(val) == 7:
                items.append((leds, hex_to_rgb(val)))
            elif val in self.display._fns:
                items.append((leds, val))
                anim = anim or self.display.is_animated(val)
            else:
                continue
            clean[sid] = val
        self.paint = clean
        self._paint_items = items
        self._paint_animated = anim
        self._paint_ver += 1
        self.set_mode("playground")

    def set_power(self, on):
        self.power = bool(on)
        self._last = None

    def apply_control(self, cmd):
        """Apply a command from Home Assistant.

        Any of these keys, all optional:
          power: bool, brightness: 1..100, speed: 1..10,
          color1 / color2: "#rrggbb", pattern: pattern key,
          mode: clock | timer | stopwatch, night_enabled: bool,
          timer: {"action": set|start|pause|resume|cancel|adjust, "seconds": n},
          stopwatch: {"action": start|resume|stop|reset}
        Returns the new state_dict().
        """
        from display import PATTERN_KEYS
        s = dict(self.settings)
        changed = False
        if "power" in cmd:
            self.set_power(cmd["power"])
        if "brightness" in cmd:
            s["brightness"] = max(1, min(100, int(cmd["brightness"])))
            changed = True
        if "speed" in cmd:
            s["speed"] = max(1, min(10, int(cmd["speed"])))
            changed = True
        for k in ("color1", "color2"):
            v = cmd.get(k)
            if isinstance(v, str) and len(v) == 7 and v[0] == "#":
                s[k] = v.lower()
                changed = True
                # Patterns that ignore colour 1 switch to solid so the new
                # colour actually shows up.
                if (k == "color1" and "pattern" not in cmd
                        and s["color_mode"] in COLOR_IGNORING_PATTERNS):
                    s["color_mode"] = "solid"
        if "night_enabled" in cmd:
            s["night_enabled"] = bool(cmd["night_enabled"])
            changed = True
        if cmd.get("pattern") in PATTERN_KEYS:
            s["color_mode"] = cmd["pattern"]
            changed = True
        if changed:
            self._dirty_at = ticks_ms()
            self.update_settings(s)
        if cmd.get("mode") in ("clock", "timer", "stopwatch"):
            self.set_mode(cmd["mode"])

        t = cmd.get("timer")
        if isinstance(t, dict):
            act = t.get("action")
            if act == "start":
                if t.get("seconds"):
                    self.timer.set(int(t["seconds"]))
                self.timer.start()
                self.set_mode("timer")
            elif act == "set":
                if not self.timer.running:
                    self.timer.set(int(t["seconds"]))
            elif act == "resume":
                if self.timer.state() == "paused":
                    self.timer.start()
                self.set_mode("timer")
            elif act == "pause":
                self.timer.pause()
            elif act == "cancel":
                self.timer.reset()
                if self.mode == "timer":
                    self.set_mode("clock")
            elif act == "adjust":
                self.timer.adjust(int(t.get("seconds", 0)))

        sw = cmd.get("stopwatch")
        if isinstance(sw, dict):
            act = sw.get("action")
            if act == "start":              # always a fresh start from 00:00
                self.stopwatch.reset()
                self.stopwatch.start()
                self.set_mode("stopwatch")
            elif act == "resume":
                self.stopwatch.start()
                self.set_mode("stopwatch")
            elif act == "stop":
                self.stopwatch.stop()
            elif act == "reset":
                self.stopwatch.reset()
        self._last = None
        return self.state_dict()

    def flash(self, text, ms=1500):
        """Queue a temporary message (shown before the normal display)."""
        self._flash.append((text, ms))

    # ------------------------------------------------------------ frame
    def frame(self, now):
        """(text, colon_upper, colon_lower) for the current moment."""
        if self._flash:
            if self._flash_until is None:
                self._flash_until = ticks_add(now, self._flash[0][1])
            if ticks_diff(self._flash_until, now) > 0:
                return self._flash[0][0], False, False
            self._flash.pop(0)
            self._flash_until = None
            return self.frame(now)

        if self.status:
            return self.status, False, False

        if self.booting:
            return "8888", True, True

        blink = (now // 500) % 2 == 0       # 1 Hz, 50% duty

        if self.mode == "playground":
            return "PLAy", False, False

        if self.mode == "timer":
            t = self.timer
            r = t.remaining(now)
            st = t.state()
            if st == "finished":
                # flash 00:00 for a minute, then stay on
                if ticks_diff(now, t.finished_at) < 60000 and not blink:
                    return "    ", False, False
                return "0000", True, True
            colon = blink if st == "paused" else True
            return _mmss((r + 999) // 1000), colon, colon

        if self.mode == "stopwatch":
            sw = self.stopwatch
            colon = blink if sw.state() == "paused" else True
            return _mmss(sw.elapsed(now) // 1000), colon, colon

        # clock
        if not timekeeping.synced:
            return "----", True, True
        s = self.settings
        h, m, sec = timekeeping.local_hms(s["tz"])
        if s["hour_format"] == 12:
            h = h % 12 or 12
            text = ("%02d%02d" if s["leading_zero"] else "%2d%02d") % (h, m)
        else:
            text = "%02d%02d" % (h, m)
        colon = (sec % 2 == 0) if s["colon_blink"] else True
        return text, colon, colon

    def render(self, now=None):
        if now is None:
            now = ticks_ms()
        disp = self.display
        tick = now // 40                    # animation frame number (25 fps)
        self._update_night(now)

        if self.booting and not self._flash:
            key = ("boot", tick)
            if key != self._last:
                disp.show("8888", True, True, now, "rainbow", config.BOOT_RAINBOW_SPEED)
                self._last = key
            return "8888"

        if not self.power and not self.status:
            if self._last != ("off",):
                disp.clear()
                self._last = ("off",)
            return "    "

        if self.mode == "playground" and not self._flash and not self.status:
            key = ("play", self._paint_ver, tick if self._paint_animated else 0)
            if key != self._last:
                disp.show_paint(self._paint_items, now)
                self._last = key
            return "PLAy"

        text, cu, cl = self.frame(now)
        key = (text, cu, cl, tick if disp.animated else 0)
        if key != self._last:
            disp.show(text, cu, cl, now)
            self._last = key
        return text

    # ------------------------------------------------------------ api
    def state_dict(self, now=None):
        if now is None:
            now = ticks_ms()
        text, cu, cl = self.frame(now)
        s = self.settings
        t = self.timer
        return {
            "power": self.power,
            "brightness": s["brightness"],          # normal (daytime) value
            "night": self.night,                    # night dimming active now
            "shown_brightness": self.display.brightness,
            "color1": s["color1"],
            "color2": s["color2"],
            "pattern": s["color_mode"],
            "speed": s.get("speed", 5),
            "mode": self.mode,
            "paint": self.paint,
            "text": text,
            "colon": bool(cu or cl),
            "time_synced": timekeeping.synced,
            "timer": {"state": t.state(),
                      "remaining_s": (t.remaining(now) + 999) // 1000,
                      "duration_s": t.duration_ms // 1000,
                      "max_s": MAX_SECONDS},
            "stopwatch": {"state": self.stopwatch.state(),
                          "elapsed_s": self.stopwatch.elapsed(now) // 1000},
            "est_ma": self.display.est_ma,
            "wifi": self.wifi.status() if self.wifi else None,
            "ha": self.ha.status() if self.ha else None,
            "update": self.updater.status() if self.updater else None,
        }
