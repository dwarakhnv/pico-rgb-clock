# display.py - the clock's patterns, and drawing text with them.
#
# Every pattern draws into one RGB frame, only on the LEDs that are lit right
# now, using each LED's place on the clock (x, y, rad, ang, pos, group: all
# 0..255, see segment_mapping.py). leds.py then eases every change in, applies
# brightness and the power limit, and sends it.
#
# The patterns are the NanoPixel's, adjusted so that the time stays readable:
# nothing fades all the way to black.
#
# Adding one: write  def p_name(e, idx, ph)  and add it to PATTERNS. idx = the
# LEDs to draw, ph = phase that advances with the speed setting.

import math
import config
from leds import Strips
from segment_mapping import Layout
from settings import hex_to_rgb

try:
    import micropython
except ImportError:          # desktop Python (tests): decorators do nothing
    class micropython:
        @staticmethod
        def native(f):
            return f

try:
    from random import getrandbits
except ImportError:
    from urandom import getrandbits

# Hue wheel 0..255 -> r,g,b (3 bytes per hue), built once.
WHEEL = bytearray(768)
for _h in range(256):
    if _h < 85:
        _c = (255 - _h * 3, _h * 3, 0)
    elif _h < 170:
        _c = (0, 255 - (_h - 85) * 3, (_h - 85) * 3)
    else:
        _c = ((_h - 170) * 3, 0, 255 - (_h - 170) * 3)
    WHEEL[_h * 3], WHEEL[_h * 3 + 1], WHEEL[_h * 3 + 2] = _c

# One sine period over 0..255 -> 0..255.
SIN = bytearray(int(127.5 + 127.5 * math.sin(_h * math.pi / 128)) for _h in range(256))


# ---------------------------------------------------------------- helpers
@micropython.native
def _fill(f, idx, r, g, b):
    for i in idx:
        j = i * 3
        f[j] = r
        f[j + 1] = g
        f[j + 2] = b


@micropython.native
def _hue_by(f, idx, coord, ph, mul):
    W = WHEEL
    for i in idx:
        h = (coord[i] * mul - ph) & 255
        h *= 3
        j = i * 3
        f[j] = W[h]
        f[j + 1] = W[h + 1]
        f[j + 2] = W[h + 2]


@micropython.native
def _blend_by(f, idx, coord, ph, c1, c2, sharp):
    """Mix c1/c2 with a moving triangle wave over coord. sharp>1 -> thin bands."""
    r1, g1, b1 = c1
    r2, g2, b2 = c2
    for i in idx:
        v = ((coord[i] << 1) - ph) & 511
        if v > 255:
            v = 511 - v
        v = v * sharp - (sharp - 1) * 255
        if v < 0:
            v = 0
        j = i * 3
        f[j] = r2 + (r1 - r2) * v // 255
        f[j + 1] = g2 + (g1 - g2) * v // 255
        f[j + 2] = b2 + (b1 - b2) * v // 255


@micropython.native
def _glow(f, i, v, c1, c2):
    """One LED: colour 1 at strength v (0..255) over half-bright colour 2."""
    r = c2[0] >> 1
    g = c2[1] >> 1
    b = c2[2] >> 1
    j = i * 3
    f[j] = r + (c1[0] - r) * v // 255
    f[j + 1] = g + (c1[1] - g) * v // 255
    f[j + 2] = b + (c1[2] - b) * v // 255


@micropython.native
def _tail(d, fade):
    """Strength 0..255 at distance d (0..255) behind a moving head: a soft
    front edge, then a tail. Bigger fade = shorter tail."""
    if d > 204:
        return (d - 204) * 5           # just ahead of the head: fading in
    v = 255 - d * fade
    return 0 if v < 0 else v


# ---------------------------------------------------------------- patterns
def p_solid(e, idx, ph):
    _fill(e.frame, idx, *e.c1)


@micropython.native
def p_gradient(e, idx, ph):
    f = e.frame
    xs = e.gpos
    r1, g1, b1 = e.c1
    r2, g2, b2 = e.c2
    for i in idx:
        t = xs[i]
        j = i * 3
        f[j] = r1 + (r2 - r1) * t // 255
        f[j + 1] = g1 + (g2 - g1) * t // 255
        f[j + 2] = b1 + (b2 - b1) * t // 255


def p_rainbow(e, idx, ph):
    _hue_by(e.frame, idx, e.layout.pos_x, ph, 1)


def p_rainbow_vertical(e, idx, ph):
    _hue_by(e.frame, idx, e.layout.pos_y, ph, 1)


def p_rainbow_radial(e, idx, ph):
    _hue_by(e.frame, idx, e.layout.rad, ph, 1)


def p_rainbow_spin(e, idx, ph):
    _hue_by(e.frame, idx, e.layout.ang, ph, 1)


def p_rainbow_digits(e, idx, ph):
    _hue_by(e.frame, idx, e.layout.group, ph, 51)


def p_color_cycle(e, idx, ph):
    h = (ph & 255) * 3
    _fill(e.frame, idx, WHEEL[h], WHEEL[h + 1], WHEEL[h + 2])


def p_breathe(e, idx, ph):
    v = 40 + SIN[ph & 255] * 215 // 255
    r, g, b = e.c1
    _fill(e.frame, idx, r * v // 255, g * v // 255, b * v // 255)


def p_wave(e, idx, ph):
    _blend_by(e.frame, idx, e.gpos, e.ph * 2 >> 6, e.c1, e.c2, 1)


def p_ripple(e, idx, ph):
    _blend_by(e.frame, idx, e.layout.rad, e.ph * 3 >> 6, e.c1, e.c2, 4)


@micropython.native
def p_marquee(e, idx, ph):
    """Bands of 3 LEDs of each colour moving along the strip, soft edges."""
    f = e.frame
    r1, g1, b1 = e.c1
    r2, g2, b2 = e.c2
    p = e.ph * 3 >> 6
    for i in idx:
        v = ((i * 43 - p) & 255) * 2
        if v > 255:
            v = 511 - v
        v = (v - 64) * 2
        if v < 0:
            v = 0
        elif v > 255:
            v = 255
        j = i * 3
        f[j] = r2 + (r1 - r2) * v // 255
        f[j + 1] = g2 + (g1 - g2) * v // 255
        f[j + 2] = b2 + (b1 - b2) * v // 255


@micropython.native
def p_comet(e, idx, ph):
    """A colour-1 comet with a fading tail runs through every digit."""
    f = e.frame
    pos = e.layout.pos
    c1 = e.c1
    c2 = e.c2
    p = e.ph * 2 >> 6
    for i in idx:
        _glow(f, i, _tail((p - pos[i]) & 255, 3), c1, c2)


@micropython.native
def p_twinkle(e, idx, ph):
    f = e.frame
    sp = e.spark
    r1, g1, b1 = e.c1
    r2, g2, b2 = e.c2
    decay = e.per_frame(4 + e.speed * 2)
    for i in idx:
        s = sp[i]
        s = s - decay if s > decay else 0
        if s == 0 and getrandbits(8) == 0:
            s = 255
        sp[i] = s
        s = (255 - s) * 5 if s > 205 else s * 5 >> 2    # fade in, then out
        if s > 255:
            s = 255
        j = i * 3
        f[j] = r1 + (r2 - r1) * s // 255
        f[j + 1] = g1 + (g2 - g1) * s // 255
        f[j + 2] = b1 + (b2 - b1) * s // 255


@micropython.native
def p_fire(e, idx, ph):
    """Flames licking upwards, hottest at the bottom of the digits."""
    f = e.frame
    S = SIN
    xs = e.layout.pos_x
    ys = e.layout.pos_y
    p1 = e.ph * 3 >> 6
    p2 = e.ph * 5 >> 6
    for i in idx:
        x = xs[i]
        y = ys[i]
        h = ((y * 200 >> 8) - 40
             + ((S[(x * 5 + y * 2 + p1) & 255] + S[(y * 4 - x * 9 + p2) & 255]) >> 2))
        if h < 0:
            h = 0
        elif h > 255:
            h = 255
        r = 100 + h * 2
        g = (h - 50) * 2
        b = (h - 210) * 2
        j = i * 3
        f[j] = 255 if r > 255 else r
        f[j + 1] = 0 if g < 0 else (200 if g > 200 else g)
        f[j + 2] = 0 if b < 0 else b


@micropython.native
def p_plasma(e, idx, ph):
    """Soft blobs of rainbow colour drifting through each other."""
    f = e.frame
    W = WHEEL
    S = SIN
    xs = e.layout.pos_x
    ys = e.layout.pos_y
    rad = e.layout.rad
    p2 = ph >> 1
    for i in idx:
        h = (S[(xs[i] + ph) & 255] + S[(ys[i] - p2) & 255]
             + S[(rad[i] + xs[i] - ph) & 255]) >> 1
        h = (h + p2 & 255) * 3
        j = i * 3
        f[j] = W[h]
        f[j + 1] = W[h + 1]
        f[j + 2] = W[h + 2]


@micropython.native
def p_aurora(e, idx, ph):
    """Northern lights: green, teal and violet curtains."""
    f = e.frame
    W = WHEEL
    S = SIN
    xs = e.layout.pos_x
    ys = e.layout.pos_y
    p2 = ph >> 1
    for i in idx:
        x = xs[i]
        y = ys[i]
        a = S[(x + (y >> 1) + p2) & 255]
        v = S[(x * 2 - y - ph) & 255]
        v = 65 + (v * v >> 8) * 190 // 255
        h = (85 + (a * 115 >> 8)) * 3       # green .. violet
        j = i * 3
        f[j] = W[h] * v >> 8
        f[j + 1] = W[h + 1] * v >> 8
        f[j + 2] = W[h + 2] * v >> 8


@micropython.native
def p_spiral(e, idx, ph):
    """Rainbow spiral winding out from the centre."""
    f = e.frame
    W = WHEEL
    ang = e.layout.ang
    rad = e.layout.rad
    for i in idx:
        h = ((ang[i] + rad[i] - ph) & 255) * 3
        j = i * 3
        f[j] = W[h]
        f[j + 1] = W[h + 1]
        f[j + 2] = W[h + 2]


@micropython.native
def p_radar(e, idx, ph):
    """A beam sweeping round the centre with a fading trail."""
    f = e.frame
    ang = e.layout.ang
    c1 = e.c1
    c2 = e.c2
    p = e.ph * 2 >> 6
    for i in idx:
        _glow(f, i, _tail((p - ang[i]) & 255, 2), c1, c2)


@micropython.native
def p_scanner(e, idx, ph):
    """A bright bar gliding left and right."""
    f = e.frame
    xs = e.layout.pos_x
    c1 = e.c1
    c2 = e.c2
    p = (e.ph * 2 >> 6) & 511
    if p > 255:
        p = 511 - p
    for i in idx:
        d = xs[i] - p
        if d < 0:
            d = -d
        v = 255 - d * 7
        _glow(f, i, 0 if v < 0 else v, c1, c2)


@micropython.native
def p_rain(e, idx, ph):
    """Drops falling from top to bottom, each column at its own time."""
    f = e.frame
    xs = e.layout.pos_x
    ys = e.layout.pos_y
    c1 = e.c1
    c2 = e.c2
    p = e.ph * 2 >> 6
    for i in idx:
        _glow(f, i, _tail((p + (xs[i] >> 3) * 103 - ys[i]) & 255, 4), c1, c2)


@micropython.native
def p_confetti(e, idx, ph):
    """Every LED lights up in a random colour now and then, and settles down
    to a dim version of it."""
    f = e.frame
    W = WHEEL
    sp = e.spark
    hue = e.hue
    decay = e.per_frame(2 + e.speed)
    for i in idx:
        s = sp[i]
        s = s - decay if s > decay else 0
        if s == 0 and getrandbits(6) == 0:
            s = 255
            hue[i] = getrandbits(8)
        sp[i] = s
        s = (255 - s) * 5 if s > 205 else s * 5 >> 2    # fade in, then out
        if s > 255:
            s = 255
        s = 60 + s * 195 // 255
        h = hue[i] * 3
        j = i * 3
        f[j] = W[h] * s >> 8
        f[j + 1] = W[h + 1] * s >> 8
        f[j + 2] = W[h + 2] * s >> 8


@micropython.native
def p_piece_fade(e, idx, ph):
    """Every digit fades from one random colour to the next, out of step."""
    ph_ = e.group_hue
    for k in range(5):
        t = (ph >> 1) + k * 97
        n = (t >> 8) & 127              # which colour this digit is on
        t = (t & 255) * 2 - 255         # hold for half the time, then fade
        if t < 0:
            t = 0
        a = (n * 89 + k * 57) & 255
        b = (((n + 1) & 127) * 89 + k * 57) & 255
        d = (b - a) & 255               # the short way round the wheel
        if d > 127:
            d -= 256
        ph_[k] = (a + d * t // 255) & 255
    f = e.frame
    W = WHEEL
    pc = e.layout.group
    for i in idx:
        h = ph_[pc[i]] * 3
        j = i * 3
        f[j] = W[h]
        f[j + 1] = W[h + 1]
        f[j + 2] = W[h + 2]


def p_heartbeat(e, idx, ph):
    # two beats, then a rest
    p = (e.ph * 2 >> 6) & 255
    if p < 50:
        v = SIN[(p * 128 // 50) & 255] * 2 - 255
    elif 60 <= p < 120:
        v = (SIN[((p - 60) * 128 // 60) & 255] * 2 - 255) * 6 // 10
    else:
        v = 0
    v = 45 + max(0, v) * 210 // 255
    r, g, b = e.c1
    _fill(e.frame, idx, r * v // 255, g * v // 255, b * v // 255)


@micropython.native
def _intro(f, idx, xs, ph, edge):
    """Start-up rainbow. LEDs right of edge are still dark."""
    W = WHEEL
    for i in idx:
        x = xs[i]
        v = (edge - x) * 8              # soft leading edge
        if v < 0:
            v = 0
        elif v > 256:
            v = 256
        h = ((x - ph) & 255) * 3
        j = i * 3
        f[j] = W[h] * v >> 8
        f[j + 1] = W[h + 1] * v >> 8
        f[j + 2] = W[h + 2] * v >> 8


SOFT = 32           # width of that soft edge, in x units (256 / 8)

# (key, label, function) - shown on the web page in this order.
PATTERNS = (
    ("solid", "Solid (colour 1)", p_solid),
    ("gradient", "Gradient (colour 1 to 2)", p_gradient),
    ("rainbow", "Rainbow - left to right", p_rainbow),
    ("rainbow_vertical", "Rainbow - top to bottom", p_rainbow_vertical),
    ("rainbow_radial", "Rainbow rings from the centre", p_rainbow_radial),
    ("rainbow_spin", "Rainbow spinning around the centre", p_rainbow_spin),
    ("rainbow_digits", "Rainbow - one colour per digit", p_rainbow_digits),
    ("color_cycle", "Colour cycle (whole clock)", p_color_cycle),
    ("breathe", "Breathe (colour 1)", p_breathe),
    ("wave", "Wave (colour 1 / 2 flowing)", p_wave),
    ("ripple", "Ripple rings (colour 1 on colour 2)", p_ripple),
    ("comet", "Comet running through each digit", p_comet),
    ("twinkle", "Twinkle (colour 2 sparkles on colour 1)", p_twinkle),
    ("fire", "Fire - flames from the bottom", p_fire),
    ("plasma", "Plasma - drifting rainbow blobs", p_plasma),
    ("aurora", "Aurora - green and violet curtains", p_aurora),
    ("spiral", "Rainbow spiral from the centre", p_spiral),
    ("radar", "Radar beam (colour 1 on colour 2)", p_radar),
    ("scanner", "Scanner bar left and right (colour 1 on colour 2)", p_scanner),
    ("rain", "Rain falling (colour 1 on colour 2)", p_rain),
    ("confetti", "Confetti - random colour pops", p_confetti),
    ("piece_fade", "Colour shuffle - each digit fades on its own", p_piece_fade),
    ("heartbeat", "Heartbeat (colour 1)", p_heartbeat),
    ("marquee", "Marquee (colour 1 / 2 chasing)", p_marquee),
)
PATTERN_FN = {k: fn for k, _l, fn in PATTERNS}
PATTERN_KEYS = tuple(p[0] for p in PATTERNS)
# Patterns that don't use colour 1.
IGNORES_COLOR1 = ("rainbow", "rainbow_vertical", "rainbow_radial", "rainbow_spin",
                  "rainbow_digits", "color_cycle", "fire", "plasma", "aurora",
                  "spiral", "confetti", "piece_fade")


def brightness_scale(pct):
    """1..100 % -> 0..4096. Mostly a perceptual (squared) curve. The linear part
    gives low settings more than the one or two steps the LEDs would otherwise
    have there, which is what makes dim fades look like blinking."""
    pct = max(1, min(100, int(pct)))
    return int((1 + 0.2 * pct + 0.0234 * pct * pct) * 4096 / 255)


class ClockDisplay:
    MAX_STEP_MS = 60        # after a hiccup, carry on from there instead of jumping

    def __init__(self):
        self.layout = Layout()
        n = self.layout.led_count
        self.strips = Strips(self.layout)
        self.frame = self.strips.frame
        self.spark = bytearray(n)
        self.hue = bytearray(getrandbits(8) for _ in range(n))  # confetti colours
        self.group_hue = bytearray(5)                           # colour shuffle
        self.ph = 0                 # phase accumulator (x64)
        self.dt = 25                # ms since the previous frame
        self.boot_ms = 0            # how long the start-up rainbow has been running
        self._last = None
        self._lit = {}              # text -> LEDs, for the last few texts
        self.apply({"pattern": "solid", "color1": "#ffffff", "color2": "#ffffff",
                    "gradient_dir": "horizontal", "brightness": 30, "speed": 5})
        self.clear()                # after a restart the old picture is still lit

    @property
    def est_ma(self):
        return self.strips.outputs[0].est_ma

    def apply(self, look):
        self.fn = PATTERN_FN.get(look["pattern"], p_solid)
        self.c1 = hex_to_rgb(look["color1"])
        self.c2 = hex_to_rgb(look["color2"])
        self.gpos = (self.layout.pos_y if look["gradient_dir"] == "vertical"
                     else self.layout.pos_x)
        self.speed = max(1, min(10, int(look["speed"])))
        self.scale = brightness_scale(look["brightness"])

    def soften(self, ms=1200):
        """Fade slowly into whatever is shown next, instead of quickly."""
        self.strips._ease = ms

    def per_frame(self, amount):
        """An amount meant for a 25 ms frame, adjusted to the real frame time."""
        return max(1, (amount * self.dt + 12) // 25)

    def lit(self, text, colon_upper, colon_lower):
        key = (text, colon_upper, colon_lower)
        leds = self._lit.get(key)
        if leds is None:
            if len(self._lit) > 7:
                self._lit.clear()
            leds = self._lit[key] = self.layout.lit_leds(text, colon_upper, colon_lower)
        return leds

    def _begin(self, now):
        dt = now - self._last if self._last is not None else 25
        self._last = now
        if dt < 0 or dt > self.MAX_STEP_MS:
            dt = self.MAX_STEP_MS
        self.dt = dt
        self.ph = (self.ph + dt * self.speed) & 0xFFFFFF
        self.strips.clear_frame()
        return (self.ph >> 6) & 0xFFFF

    def show(self, text, colon_upper, colon_lower, now, on=True):
        ph = self._begin(now)
        self.fn(self, self.lit(text, colon_upper, colon_lower), ph)
        self.strips.show(self.scale if on else 0, self.dt)

    def show_paint(self, items, now, on=True):
        """Playground: items is a list of (LEDs, pattern function or rgb)."""
        ph = self._begin(now)
        for leds, paint in items:
            if isinstance(paint, tuple):
                _fill(self.frame, leds, *paint)
            else:
                paint(self, leds, ph)
        self.strips.show(self.scale if on else 0, self.dt)

    def show_boot(self, now):
        """The start-up rainbow: sweeps in from the left, then keeps flowing."""
        self._begin(now)
        if self.boot_ms == 0:
            self.strips._scale = self.scale     # the sweep is the fade-in
        self.boot_ms += self.dt
        full = 255 + SOFT
        edge = min(full, full * self.boot_ms // max(1, config.INTRO_SWEEP_MS))
        _intro(self.frame, self.lit("8888", True, True), self.layout.pos_x,
               self.boot_ms * config.BOOT_RAINBOW_SPEED >> 6, edge)
        self.strips.show(self.scale, self.dt)

    def show_only(self, leds, color):
        """Some LEDs in one colour at once, for test_wiring.py."""
        self.strips._ease = 0
        self.strips._scale = self.scale
        self.strips.clear_frame()
        _fill(self.frame, leds, *color)
        self.strips.show(self.scale, 25)

    def clear(self):
        self.strips._scale = 0
        self.strips.show(0)
