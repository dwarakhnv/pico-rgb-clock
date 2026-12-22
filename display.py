# display.py - drives the WS2812B strip: colour patterns, brightness, power limit.

import config
from segment_mapping import Layout
from settings import hex_to_rgb

try:
    from random import getrandbits
except ImportError:
    from urandom import getrandbits

try:
    from machine import Pin
    from neopixel import NeoPixel
except ImportError:  # desktop Python: in-memory stand-in for testing
    Pin = None

    class NeoPixel:
        def __init__(self, pin, n):
            self.n = n
            self.pixels = [(0, 0, 0)] * n

        def fill(self, c):
            self.pixels = [c] * self.n

        def __setitem__(self, i, c):
            self.pixels[i] = c

        def __getitem__(self, i):
            return self.pixels[i]

        def write(self):
            pass


# (key, label) - shown in the web UI in this order.
PATTERNS = (
    ("solid", "Solid (colour 1)"),
    ("gradient", "Gradient (colour 1 to 2)"),
    ("rainbow", "Rainbow - left to right"),
    ("rainbow_vertical", "Rainbow - top to bottom"),
    ("rainbow_digits", "Rainbow - one colour per digit"),
    ("color_cycle", "Colour cycle (whole clock)"),
    ("breathe", "Breathe (colour 1 fading)"),
    ("wave", "Wave (colour 1 / 2 flowing)"),
    ("fire", "Fire"),
    ("twinkle", "Twinkle (colour 2 sparkles on colour 1)"),
    ("marquee", "Marquee (colour 1 / 2 chasing)"),
)
PATTERN_KEYS = tuple(p[0] for p in PATTERNS)
STATIC_PATTERNS = ("solid", "gradient")


def wheel(pos):
    """Hue 0..255 -> (r, g, b) at full saturation."""
    pos &= 255
    if pos < 85:
        return (255 - pos * 3, pos * 3, 0)
    if pos < 170:
        pos -= 85
        return (0, 255 - pos * 3, pos * 3)
    pos -= 170
    return (pos * 3, 0, 255 - pos * 3)


def _lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t // 255,
            a[1] + (b[1] - a[1]) * t // 255,
            a[2] + (b[2] - a[2]) * t // 255)


def _tri(v):
    """0..511 triangle wave -> 0..255..0"""
    v &= 511
    return v if v < 256 else 511 - v


class ClockDisplay:
    def __init__(self):
        self.layout = Layout()
        n = self.layout.led_count
        pin = Pin(config.LED_PIN, Pin.OUT) if Pin else None
        self.np = NeoPixel(pin, n)
        self._heat = bytearray(n)
        self._spark = bytearray(n)
        self.est_ma = 0
        self._fns = {
            "solid": self._p_solid,
            "gradient": self._p_gradient,
            "rainbow": self._p_rainbow,
            "rainbow_vertical": self._p_rainbow_vertical,
            "rainbow_digits": self._p_rainbow_digits,
            "color_cycle": self._p_color_cycle,
            "breathe": self._p_breathe,
            "wave": self._p_wave,
            "fire": self._p_fire,
            "twinkle": self._p_twinkle,
            "marquee": self._p_marquee,
        }
        self.apply_settings({"color_mode": "solid", "color1": "#ffffff",
                             "color2": "#ffffff", "gradient_dir": "horizontal",
                             "brightness": 30, "speed": 5})
        self.clear()

    def apply_settings(self, s):
        p = s.get("color_mode", "solid")
        self.pattern = p if p in self._fns else "solid"
        self.c1 = hex_to_rgb(s["color1"])
        self.c2 = hex_to_rgb(s["color2"])
        self.gpos = self.layout.pos_y if s["gradient_dir"] == "vertical" else self.layout.pos_x
        self.speed = max(1, min(10, int(s.get("speed", 5))))
        self.set_brightness(s["brightness"])

    def set_brightness(self, b):
        """Brightness 1..100 %. Used for the normal value and night dimming."""
        b = max(1, min(100, int(b)))
        self.brightness = b
        # Rough perceptual curve so the low end of the slider is usable.
        self.scale = max(1, b * b * 255 // 10000)

    @staticmethod
    def is_animated(pattern):
        return pattern not in STATIC_PATTERNS and pattern in PATTERN_KEYS

    @property
    def animated(self):
        return self.is_animated(self.pattern)

    def clear(self):
        self.np.fill((0, 0, 0))
        self.np.write()

    # ------------------------------------------------------------ patterns
    # Each takes (led index, phase) and returns an (r, g, b) before brightness.
    def _p_solid(self, i, ph):
        return self.c1

    def _p_gradient(self, i, ph):
        return _lerp(self.c1, self.c2, self.gpos[i])

    def _p_rainbow(self, i, ph):
        return wheel(self.layout.pos_x[i] - ph)

    def _p_rainbow_vertical(self, i, ph):
        return wheel(self.layout.pos_y[i] - ph)

    def _p_rainbow_digits(self, i, ph):
        return wheel(self.layout.group[i] * 51 + ph)

    def _p_color_cycle(self, i, ph):
        return wheel(ph)

    def _p_breathe(self, i, ph):
        lvl = 12 + _tri(ph * 3) * 243 // 255
        c = self.c1
        return (c[0] * lvl // 255, c[1] * lvl // 255, c[2] * lvl // 255)

    def _p_wave(self, i, ph):
        return _lerp(self.c1, self.c2, _tri(self.gpos[i] * 2 + ph * 3))

    def _p_fire(self, i, ph):
        h = (self._heat[i] * 3 + getrandbits(8)) >> 2
        self._heat[i] = h
        return (110 + h * 145 // 255, h * h // 420, 0)

    def _p_twinkle(self, i, ph):
        s = self._spark[i]
        decay = 6 + self.speed * 3
        s = s - decay if s > decay else 0
        if s == 0 and getrandbits(7) == 0:
            s = 255
        self._spark[i] = s
        return _lerp(self.c1, self.c2, s)

    def _p_marquee(self, i, ph):
        return self.c1 if ((i - ph // 4) // 3) & 1 else self.c2

    # ------------------------------------------------------------ output
    def _render(self, items, now, speed=None):
        """items: list of (led indices, paint). paint is a pattern key or an
        (r, g, b) tuple."""
        ph = now * (speed or self.speed) // 80
        sc = self.scale
        leds = []
        colors = []
        total = 0
        fns = self._fns
        for group, paint in items:
            if isinstance(paint, tuple):
                fn = None
                base = paint
            else:
                fn = fns.get(paint, self._p_solid)
            for i in group:
                if fn:
                    base = fn(i, ph)
                r, g, b = base[0] * sc // 255, base[1] * sc // 255, base[2] * sc // 255
                leds.append(i)
                colors.append((r, g, b))
                total += r + g + b

        # Power limit: estimated mA = channel sum * mA-per-channel / 255.
        idle = self.layout.led_count * config.IDLE_MA_PER_LED
        ma = total * config.MA_PER_CHANNEL // 255 + idle
        budget = config.MAX_CURRENT_MA - idle
        if ma - idle > budget > 0:
            num, den = budget, ma - idle
            colors = [(r * num // den, g * num // den, b * num // den)
                      for (r, g, b) in colors]
            ma = budget + idle
        self.est_ma = ma

        np = self.np
        np.fill((0, 0, 0))
        for k in range(len(leds)):
            np[leds[k]] = colors[k]
        np.write()

    def show(self, text, colon_upper=False, colon_lower=False, now=0,
             pattern=None, speed=None):
        leds = self.layout.lit_leds(text, colon_upper, colon_lower)
        self._render([(leds, pattern or self.pattern)], now, speed)

    def show_paint(self, items, now=0):
        """Playground: items is a list of (led indices, pattern key or rgb)."""
        self._render(items, now)

    def test_all(self, color=(255, 255, 255)):
        """Light every mapped LED in one colour (respecting the power limit)."""
        self._render([(self.layout.lit_leds("8888", True, True), color)], 0)
