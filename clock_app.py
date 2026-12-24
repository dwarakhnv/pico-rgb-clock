# clock_app.py - what to show: clock, timer, stopwatch and status messages, and
# in which look.
#
# A "look" is on/off, brightness, pattern, speed, both colours and the gradient
# direction.
#   self.day    the normal look (saved to flash, except on/off)
#   self.live   only while night mode is active: a temporary copy of the night
#               look. Changes made during the night go here, so the normal look
#               comes back untouched when night mode ends.
#
# Cycle mode changes the normal look every so often. It waits while night mode
# is active, while the display is off and in the playground.
#
# Always On: "on" is then True in every look, and requests to turn it off are
# ignored, wherever they come from.

import config
import settings as settings_mod
import timekeeping
from display import PATTERN_FN, IGNORES_COLOR1
from timekeeping import ticks_ms, ticks_diff, ticks_add

MAX_SECONDS = 99 * 60 + 59      # MM:SS display limit
SAVE_DELAY_MS = 3000            # batch slider drags into one flash write
MAX_FAVORITES = 20
MAX_NAME = 30
MAX_CYCLE_ITEMS = 50
MAX_CYCLE_MINUTES = 24 * 60

STYLE_KEYS = ("pattern", "speed", "color1", "color2", "gradient_dir")   # = a favourite
LOOK_KEYS = ("on", "brightness") + STYLE_KEYS
CYCLE_KEYS = ("speed", "color1", "color2", "gradient_dir")
# Their names in settings.json, which older versions can still read.
DAY_NAMES = {"brightness": "brightness", "pattern": "color_mode", "speed": "speed",
             "color1": "color1", "color2": "color2", "gradient_dir": "gradient_dir"}
NIGHT_NAMES = {"on": "night_on", "brightness": "night_brightness",
               "pattern": "night_pattern", "speed": "night_speed",
               "color1": "night_color1", "color2": "night_color2",
               "gradient_dir": "night_dir"}


def _minutes(hhmm):
    """'22:30' -> 1350. Raises ValueError if it isn't a time."""
    h, m = str(hhmm).split(":")
    h, m = int(h), int(m)
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError("bad time")
    return h * 60 + m


def _clean(k, v):
    """Checked value for a look key. Raises ValueError/TypeError if bad."""
    if k == "on":
        return bool(v)
    if k == "brightness":
        return max(1, min(100, int(v)))
    if k == "speed":
        return max(1, min(10, int(v)))
    if k == "pattern":
        if v in PATTERN_FN:
            return v
    elif k == "gradient_dir":
        if v in ("horizontal", "vertical"):
            return v
    elif k in ("color1", "color2"):
        v = str(v)
        if len(v) == 7 and v[0] == "#":
            int(v[1:], 16)
            return v.lower()
    raise ValueError(k)


def _apply_look(target, d, keys=LOOK_KEYS):
    """Copy the valid look values of d into target. Returns the keys set."""
    done = []
    for k in keys:
        if k in d:
            try:
                target[k] = _clean(k, d[k])
                done.append(k)
            except (ValueError, TypeError):
                pass
    return done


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


DAY_DEFAULTS = {"on": True, "brightness": 40, "pattern": "solid", "speed": 5,
                "color1": "#ff5a00", "color2": "#0050ff", "gradient_dir": "horizontal"}


class ClockApp:
    MODES = ("clock", "timer", "stopwatch", "playground")
    MAX_FAVORITES = MAX_FAVORITES

    def __init__(self, display, settings):
        self.display = display
        self.settings = settings
        self.mode = "clock"
        self.timer = Timer()
        self.stopwatch = Stopwatch()
        self.status = None              # persistent text, e.g. " AP "
        self._flash = []                # queue of (text, duration_ms)
        self._flash_until = None
        self.booting = False            # rainbow "8888" while starting up
        self.paint = {}                 # playground: segment id -> paint
        self._paint_items = []
        self.wifi = None                # set by main.py once booted
        self.ha = None
        self.updater = None
        self._shown_ip = None
        self._dirty_at = None           # unsaved changes since
        self.fav_ver = 0                # goes up when the favourites change

        self.day = dict(DAY_DEFAULTS)
        _apply_look(self.day, {k: settings[n] for k, n in DAY_NAMES.items()})
        self.live = None                # the night look while night mode is active
        self._manual = None     # night button: True/False, None = follow schedule
        self._sched = None      # last schedule result, None = time unknown
        self._night_at = None

        self._cycle_at = None           # last tick_cycle()
        self._cycle_ms = 0              # how long the current item has been showing
        self._cycle_pos = -1            # its place in the list, -1 = none yet
        settings["favorites"] = [f for f in settings["favorites"] if self._valid(f)]
        c = settings["cycle"]
        c["items"] = self._cycle_items(c["items"])
        c["minutes"] = max(1, min(MAX_CYCLE_MINUTES, c["minutes"]))
        display.apply(self.day)

    def tick(self):
        """Everything that has to happen regularly, called for every frame."""
        self.tick_wifi()
        self.tick_night()
        self.tick_cycle()
        self.render()
        self.save_if_due()

    def tick_wifi(self):
        """" AP " while waiting to be set up, and the address when WiFi joins.
        Once the clock knows the time, a WiFi drop-out never hides it."""
        w = self.wifi
        if w is None:
            return
        self.status = " AP " if w.state == "setup" and not timekeeping.synced else None
        if w.ip and w.ip != self._shown_ip:
            self._shown_ip = w.ip
            self.flash("IP  ", 1200)
            self.flash("%4s" % w.ip.split(".")[-1], 3000)

    def boot_done(self):
        """Fade from the start-up rainbow into the clock."""
        if self.booting:
            self.booting = False
            self.display.soften(400)

    # ------------------------------------------------------------ saving
    def _changed(self):
        self._dirty_at = ticks_ms()

    def save_if_due(self):
        """Batch quick changes (a dragged slider) into one flash write."""
        if self._dirty_at is not None and ticks_diff(ticks_ms(), self._dirty_at) > SAVE_DELAY_MS:
            self.save()

    def save(self):
        self._dirty_at = None
        for k, n in DAY_NAMES.items():
            self.settings[n] = self.day[k]
        settings_mod.save(self.settings)

    def flush(self):
        """Write pending changes now (before a reboot)."""
        if self._dirty_at is not None:
            self.save()

    # ------------------------------------------------------------ the look
    def look(self):
        """The look in effect right now."""
        return self.live if self.live is not None else self.day

    @property
    def power(self):
        return self.look()["on"]

    def update(self, d, fav=None):
        """Apply a dict of changes to the look. Unknown keys and bad values are
        ignored. During night mode they last until it ends.
        fav: the id, when d comes from a favourite."""
        if self.settings["always_on"] and "on" in d and not d["on"]:
            print("Always On: not turning off")
            d = dict(d)
            del d["on"]
            d.pop("brightness", None)       # "off" may come with brightness 0
        done = _apply_look(self.look(), d)
        if self.live is None:
            self._cycle_changed(done, fav)
            self._changed()
        self.display.apply(self.look())

    def set_options(self, d):
        """Time zone, how the time is shown, and Always On."""
        s = self.settings
        if timekeeping.is_timezone(d.get("tz")):
            s["tz"] = d["tz"]
        if d.get("hour_format") in (12, 24):
            s["hour_format"] = d["hour_format"]
        for k in ("leading_zero", "colon_blink"):
            if k in d:
                s[k] = bool(d[k])
        if "always_on" in d and bool(d["always_on"]) != s["always_on"]:
            s["always_on"] = bool(d["always_on"])
            if s["always_on"]:
                self.day["on"] = True
            if self.live is not None:       # "off during the night" counts again
                self.live["on"] = self._night_look()["on"]
            self.display.apply(self.look())
        self._changed()
        self.tick_night(force=True)

    # ------------------------------------------------------------ favourites
    @staticmethod
    def _valid(f):
        return (isinstance(f, dict) and isinstance(f.get("id"), int)
                and isinstance(f.get("name"), str) and f.get("pattern") in PATTERN_FN)

    def _favorite(self, i):
        for f in self.settings["favorites"]:
            if f["id"] == i:
                return f
        return None

    def favorite(self, d):
        """{"action": "add", "name", ...}     save a new favourite
        {"action": "edit", "id", "name", ...}
              ... = pattern, speed, color1, color2, gradient_dir. Anything left
              out comes from the current look (add) or stays as it is (edit).
        {"action": "apply" | "delete", "id"}
        Returns an error message or None."""
        favs = self.settings["favorites"]
        act = d.get("action")
        name = str(d.get("name") or "").strip()[:MAX_NAME]
        if act == "add":
            if not name:
                return "Give the favourite a name"
            if len(favs) >= MAX_FAVORITES:
                return "Favourites are full (%d)" % MAX_FAVORITES
            i = 1                               # lowest free number
            while self._favorite(i):
                i += 1
            look = self.look()
            fav = {k: look[k] for k in STYLE_KEYS}
            fav["id"] = i
            fav["name"] = name
            _apply_look(fav, d, STYLE_KEYS)
            favs.append(fav)
        else:
            fav = self._favorite(d.get("id"))
            if fav is None:
                return "That favourite no longer exists"
            if act == "apply":
                self.update({k: fav[k] for k in STYLE_KEYS if k in fav}, fav["id"])
                return None
            if act == "edit":
                if "name" in d and not name:
                    return "Give the favourite a name"
                fav["name"] = name or fav["name"]
                _apply_look(fav, d, STYLE_KEYS)
            elif act == "delete":
                favs.remove(fav)
                c = self.settings["cycle"]      # its number may be used again
                self._set_cycle_items([i for i in c["items"] if i != fav["id"]])
            else:
                return "unknown action"
        self.fav_ver += 1
        self.save()
        return None

    # ------------------------------------------------------------ night mode
    def _night_look(self):
        s = self.settings
        look = {k: s[n] for k, n in NIGHT_NAMES.items()}
        if look["pattern"] not in PATTERN_FN:           # "same"
            for k in STYLE_KEYS:
                look[k] = self.day[k]
        if s["always_on"]:
            look["on"] = True
        return look

    def night_config(self):
        s = self.settings
        d = {k: s[n] for k, n in NIGHT_NAMES.items()}
        for k in ("enabled", "start", "end"):
            d[k] = s["night_" + k]
        return d

    def set_night(self, d):
        """Change the night schedule / night look. "pattern" can be "same".
        "active": true/false is the manual button."""
        s = self.settings
        new = {}
        changed = _apply_look(new, d)
        if d.get("pattern") == "same":
            new["pattern"] = "same"
            changed.append("pattern")
        for k in changed:
            s[NIGHT_NAMES[k]] = new[k]
        save = bool(changed)
        if "enabled" in d:
            s["night_enabled"] = bool(d["enabled"])
            save = True
        for k in ("start", "end"):
            if k in d:
                try:
                    m = _minutes(d[k])
                    s["night_" + k] = "%02d:%02d" % (m // 60, m % 60)
                    save = True
                except (ValueError, TypeError):
                    pass
        if save:
            self._changed()
        # Editing the night look while it is showing: show the edit too.
        if self.live is not None and changed:
            look = self._night_look()
            style = any(k in STYLE_KEYS for k in changed)
            for k in LOOK_KEYS:
                if k in changed or (style and k in STYLE_KEYS):
                    self.live[k] = look[k]
            self.display.apply(self.live)
        if "active" in d:
            self._manual = bool(d["active"])
        self.tick_night(force=True)

    def _scheduled(self):
        """Should the schedule have night mode on now? None = time unknown."""
        s = self.settings
        if not s["night_enabled"]:
            return False
        if not timekeeping.synced:
            return None
        try:
            start, end = _minutes(s["night_start"]), _minutes(s["night_end"])
        except ValueError:
            return False
        h, m, _s = timekeeping.local_hms(s["tz"])
        now = h * 60 + m
        if start <= end:                    # e.g. 01:00 -> 06:00 (equal = never)
            return start <= now < end
        return now >= start or now < end    # crosses midnight

    def tick_night(self, force=False):
        now = ticks_ms()
        if not force and self._night_at is not None and 0 <= ticks_diff(now, self._night_at) < 1000:
            return
        self._night_at = now
        sched = self._scheduled()
        # The manual button wins until the schedule next starts or ends.
        if self._sched is not None and sched is not None and sched != self._sched \
                and not force:
            self._manual = None
        if sched is not None:
            self._sched = sched
        if self._manual is not None and self._manual == sched:
            self._manual = None
        night = self._manual if self._manual is not None else bool(sched)
        if night and self.live is None:
            self.live = self._night_look()
            self.display.apply(self.live)
        elif not night and self.live is not None:
            self.live = None
            self.display.apply(self.day)

    # ------------------------------------------------------------ cycle mode
    def _cycle_items(self, items):
        """The valid ones of a list of pattern keys and favourite ids."""
        good = []
        for i in items:
            ok = self._favorite(i) if isinstance(i, int) else \
                isinstance(i, str) and i in PATTERN_FN
            if ok and i not in good:
                good.append(i)
        return good[:MAX_CYCLE_ITEMS]

    def _set_cycle_items(self, items):
        c = self.settings["cycle"]
        pos = self._cycle_pos
        now = c["items"][pos] if 0 <= pos < len(c["items"]) else None
        c["items"] = items
        if now in items:
            self._cycle_pos = items.index(now)
        elif now is not None:
            self._cycle_pos = pos - 1       # it was removed: carry on from there
        if not items:
            c["enabled"] = False

    def set_cycle(self, d):
        """{"enabled": bool, "minutes": 1..1440, "items": [pattern | favourite id],
        "next": true}. Returns an error message or None."""
        c = self.settings["cycle"]
        items = c["items"]
        if isinstance(d.get("items"), list):
            items = self._cycle_items(d["items"])
        if d.get("enabled") and not items:
            return "Add at least one pattern or favourite first"
        if items != c["items"]:
            self._set_cycle_items(items)
        try:
            c["minutes"] = max(1, min(MAX_CYCLE_MINUTES, int(float(d["minutes"]))))
        except (KeyError, ValueError, TypeError):
            pass
        if "enabled" in d and bool(d["enabled"]) != c["enabled"]:
            c["enabled"] = bool(d["enabled"])
            if c["enabled"]:
                for k in CYCLE_KEYS:
                    c[k] = self.day[k]
                self._cycle_pos = -1
                self._cycle_ms = MAX_CYCLE_MINUTES * 60000      # first one at once
        if d.get("next") and c["enabled"]:
            self._cycle_ms = MAX_CYCLE_MINUTES * 60000
        self._changed()
        self.tick_cycle(force=True)
        return None

    def _cycle_changed(self, done, fav):
        """Someone picked something by hand while cycling: it stays for a full
        turn, and the cycle carries on after it if it is in the list."""
        c = self.settings["cycle"]
        if not c["enabled"]:
            return
        if fav is None:
            for k in CYCLE_KEYS:
                if k in done:
                    c[k] = self.day[k]
        for k in done:
            if k not in ("on", "brightness", "speed"):
                self._cycle_ms = 0
        item = fav
        if fav is None and "pattern" in done:
            item = self.day["pattern"]
        if item in c["items"]:
            self._cycle_pos = c["items"].index(item)

    def cycle_paused(self):
        """Why the cycle is waiting: "night", "off", "playground" or None."""
        if self.live is not None:
            return "night"
        if not self.day["on"]:
            return "off"
        return "playground" if self.mode == "playground" else None

    def tick_cycle(self, force=False):
        now = ticks_ms()
        if self._cycle_at is None:
            self._cycle_at = now
        dt = ticks_diff(now, self._cycle_at)
        if not force and 0 <= dt < 500:
            return
        self._cycle_at = now
        c = self.settings["cycle"]
        if self.booting or not c["enabled"] or not c["items"] or self.cycle_paused():
            return
        self._cycle_ms += max(0, dt)
        if self._cycle_ms < c["minutes"] * 60000:
            return
        self._cycle_ms = 0
        self._cycle_pos = (self._cycle_pos + 1) % len(c["items"])
        item = c["items"][self._cycle_pos]
        look = {k: c[k] for k in CYCLE_KEYS}
        if isinstance(item, int):
            look.update(self._favorite(item))
        else:
            look["pattern"] = item
        _apply_look(self.day, look, STYLE_KEYS)
        # Not saved: writing to flash at every change would wear it out.
        self.display.soften()
        self.display.apply(self.day)

    def cycle_state(self):
        c = self.settings["cycle"]
        on = c["enabled"]
        left = max(0, c["minutes"] * 60000 - self._cycle_ms) // 1000
        return {"enabled": on, "minutes": c["minutes"], "items": c["items"],
                "paused": self.cycle_paused() if on else None,
                "left_s": left if on else None}

    # ------------------------------------------------------------ control
    def set_mode(self, mode):
        if mode in self.MODES:
            self.mode = mode

    def set_paint(self, paint):
        """Playground: paint is {segment id: "#rrggbb" or pattern key}."""
        lay = self.display.layout
        clean, items = {}, []
        for sid, val in paint.items():
            leds = lay.leds_by_id(sid)
            if not leds or not isinstance(val, str):
                continue
            if val.startswith("#") and len(val) == 7:
                items.append((leds, settings_mod.hex_to_rgb(val)))
            elif val in PATTERN_FN:
                items.append((leds, PATTERN_FN[val]))
            else:
                continue
            clean[sid] = val
        self.paint = clean
        self._paint_items = items
        self.set_mode("playground")

    def timer_action(self, d):
        """{"action": set|start|pause|resume|cancel|adjust, "seconds": n}"""
        t = self.timer
        act = d.get("action")
        if act == "start":
            if d.get("seconds"):
                t.set(int(d["seconds"]))
            t.start()
            self.set_mode("timer")
        elif act == "set":
            if not t.running:
                t.set(int(d["seconds"]))
        elif act == "resume":
            if t.state() == "paused":
                t.start()
            self.set_mode("timer")
        elif act == "pause":
            t.pause()
        elif act == "cancel":
            t.reset()
            if self.mode == "timer":
                self.set_mode("clock")
        elif act == "adjust":
            t.adjust(int(d.get("seconds", 0)))

    def stopwatch_action(self, d):
        """{"action": start|resume|stop|reset}"""
        sw = self.stopwatch
        act = d.get("action")
        if act == "start":                  # always a fresh start from 00:00
            sw.reset()
            sw.start()
            self.set_mode("stopwatch")
        elif act == "resume":
            sw.start()
            self.set_mode("stopwatch")
        elif act == "stop":
            sw.stop()
        elif act == "reset":
            sw.reset()

    def pick_color(self, d):
        """update() for "make it blue": patterns that ignore colour 1 switch to
        solid, so that the new colour actually shows up."""
        if "color1" in d and "pattern" not in d and self.look()["pattern"] in IGNORES_COLOR1:
            d["pattern"] = "solid"
        self.update(d)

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
        if self.booting and not self._flash:
            disp.show_boot(now)
            return "8888"
        on = self.power or bool(self.status)
        if self.mode == "playground" and not self._flash and not self.status:
            disp.show_paint(self._paint_items, now, on)
            return "PLAy"
        text, cu, cl = self.frame(now)
        disp.show(text, cu, cl, now, on)
        return text if on else "    "

    # ------------------------------------------------------------ api
    def state_dict(self, now=None):
        if now is None:
            now = ticks_ms()
        text, cu, cl = self.frame(now)
        s = self.settings
        t = self.timer
        look = self.look()
        clock = None
        if timekeeping.synced:
            clock = "%02d:%02d" % timekeeping.local_hms(s["tz"])[:2]
        return {
            "settings": {k: look[k] for k in LOOK_KEYS},
            "options": {k: s[k] for k in ("tz", "hour_format", "leading_zero", "colon_blink",
                                          "always_on")},
            "favorites": s["favorites"],
            "night": {"active": self.live is not None,
                      "manual": self._manual is not None,
                      "config": self.night_config()},
            "cycle": self.cycle_state(),
            "mode": self.mode,
            "paint": self.paint,
            "text": text,
            "colon": bool(cu or cl),
            "time": clock,                          # None = not known yet
            "timer": {"state": t.state(),
                      "remaining_s": (t.remaining(now) + 999) // 1000,
                      "duration_s": t.duration_ms // 1000},
            "stopwatch": {"state": self.stopwatch.state(),
                          "elapsed_s": self.stopwatch.elapsed(now) // 1000},
            "est_ma": self.display.est_ma,
            "wifi": self.wifi.status() if self.wifi else None,
            "ha": self.ha.status() if self.ha else None,
            "update": self.updater.status() if self.updater else None,
        }
