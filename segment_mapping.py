# segment_mapping.py - which LED index belongs to which digit segment.
#
# Pure Python, no hardware imports: runs on MicroPython (Pico) AND on desktop
# Python, so you can sanity-check your layout before the Pico is connected:
#
#     python segment_mapping.py
#
# The physical layout itself is described in config.py. This module turns that
# description into lookup tables at boot, so changing LEDS_PER_SEGMENT, the
# colon size or the wiring order never requires touching this file.
#
# Note: MicroPython has no `enum` module, so Segment is a plain class of ints.

import math
from array import array
import config


class Segment:
    # Bit numbers follow the standard 7-segment a..g convention.
    TOP = 0            # a
    TOP_RIGHT = 1      # b
    BOTTOM_RIGHT = 2   # c
    BOTTOM = 3         # d
    BOTTOM_LEFT = 4    # e
    TOP_LEFT = 5       # f
    MIDDLE = 6         # g

    COUNT = 7
    NAMES = ("TOP", "TOP_RIGHT", "BOTTOM_RIGHT", "BOTTOM",
             "BOTTOM_LEFT", "TOP_LEFT", "MIDDLE")
    HORIZONTAL = (TOP, MIDDLE, BOTTOM)

    @staticmethod
    def from_name(name):
        return Segment.NAMES.index(name)


# ------------------------------------------------------------------ glyphs
_T = Segment.TOP
_TR = Segment.TOP_RIGHT
_BR = Segment.BOTTOM_RIGHT
_B = Segment.BOTTOM
_BL = Segment.BOTTOM_LEFT
_TL = Segment.TOP_LEFT
_M = Segment.MIDDLE


def _mask(*segments):
    m = 0
    for s in segments:
        m |= 1 << s
    return m


# Digits.
NUMBERS = {
    "0": _mask(_T, _TR, _BR, _B, _BL, _TL),
    "1": _mask(_TR, _BR),
    "2": _mask(_T, _TR, _M, _BL, _B),
    "3": _mask(_T, _TR, _M, _BR, _B),
    "4": _mask(_TL, _TR, _M, _BR),
    "5": _mask(_T, _TL, _M, _BR, _B),
    "6": _mask(_T, _TL, _M, _BL, _BR, _B),
    "7": _mask(_T, _TR, _BR),
    "8": _mask(_T, _TR, _BR, _B, _BL, _TL, _M),
    "9": _mask(_T, _TR, _BR, _B, _TL, _M),
}

# Letters. A 7-segment display can't draw every letter well; where upper and
# lower case look different both are given, and the rest are the closest
# common approximation (K, M, V, W, X are compromises).
LETTERS = {
    "A": _mask(_T, _TR, _BR, _BL, _TL, _M),
    "b": _mask(_BR, _B, _BL, _TL, _M),
    "C": _mask(_T, _B, _BL, _TL),
    "c": _mask(_B, _BL, _M),
    "d": _mask(_TR, _BR, _B, _BL, _M),
    "E": _mask(_T, _B, _BL, _TL, _M),
    "F": _mask(_T, _BL, _TL, _M),
    "G": _mask(_T, _BR, _B, _BL, _TL),
    "H": _mask(_TR, _BR, _BL, _TL, _M),
    "h": _mask(_BR, _BL, _TL, _M),
    "I": _mask(_BL, _TL),
    "i": _mask(_BL),
    "J": _mask(_TR, _BR, _B, _BL),
    "K": _mask(_T, _BR, _BL, _TL, _M),
    "L": _mask(_B, _BL, _TL),
    "M": _mask(_T, _TR, _BR, _BL, _TL),
    "n": _mask(_BR, _BL, _M),
    "O": _mask(_T, _TR, _BR, _B, _BL, _TL),
    "o": _mask(_BR, _B, _BL, _M),
    "P": _mask(_T, _TR, _BL, _TL, _M),
    "q": _mask(_T, _TR, _BR, _TL, _M),
    "r": _mask(_BL, _M),
    "S": _mask(_T, _BR, _B, _TL, _M),
    "t": _mask(_B, _BL, _TL, _M),
    "U": _mask(_TR, _BR, _B, _BL, _TL),
    "u": _mask(_BR, _B, _BL),
    "V": _mask(_TR, _BR, _B, _BL, _TL),
    "W": _mask(_TR, _B, _TL, _M),
    "X": _mask(_TR, _BR, _BL, _TL, _M),
    "y": _mask(_TR, _BR, _B, _TL, _M),
    "Z": _mask(_T, _TR, _M, _BL, _B),
}

SYMBOLS = {
    " ": 0,
    "-": _mask(_M),
    "_": _mask(_B),
    "=": _mask(_M, _B),
    "'": _mask(_TR),
    "*": _mask(_T, _TR, _TL, _M),   # degree sign
}

GLYPHS = {}
GLYPHS.update(NUMBERS)
GLYPHS.update(LETTERS)
GLYPHS.update(SYMBOLS)


def glyph(ch):
    """Segment bitmask for a character (unknown characters are blank)."""
    m = GLYPHS.get(ch)
    if m is None:
        m = GLYPHS.get(ch.upper())
    if m is None:
        m = GLYPHS.get(ch.lower(), 0)
    return m


def segments_of(ch):
    """List of Segment values lit for a character (handy for debugging)."""
    m = glyph(ch)
    return [s for s in range(Segment.COUNT) if m & (1 << s)]


# ------------------------------------------------------------------ layout
# Visual geometry (arbitrary units) used for gradients. One digit is 1.0 wide
# and 2.0 tall; this has nothing to do with the strip wiring order.
_DIGIT_W = 1.0
_DIGIT_GAP = 0.35
_COLON_W = 0.3
_HEIGHT = 2.0
_VISUAL_ORDER = ("D1", "D2", "COLON", "D3", "D4")


def _leds_for(name):
    n = config.LEDS_PER_SEGMENT
    if isinstance(n, dict):
        return n[name]
    return n


class Layout:
    """LED index tables built from config.py.

    digits[d][seg]  -> tuple of LED indices for digit d (0..3), segment seg,
                       always in natural order (left->right / top->bottom)
    colon_upper     -> tuple of LED indices for the upper colon dot
    colon_lower     -> tuple of LED indices for the lower colon dot
                       (with COLON_STYLE "line" both hold every colon LED)
    pos_x / pos_y   -> bytearray, 0..255 visual position of every LED,
                       used for gradients and rainbow effects
    rad / ang       -> the same, as distance from and angle around the centre
    pos             -> 0..255 along the strip inside each digit / the colon
    group           -> 0=D1, 1=D2, 2=colon, 3=D3, 4=D4
    led_count       -> total strip length needed
    """

    def __init__(self):
        self.digits = [[() for _ in range(Segment.COUNT)] for _ in range(4)]
        self.colon_upper = ()
        self.colon_lower = ()
        self.colon_all = ()

        idx = config.START_OFFSET
        groups = config.CHAIN_ORDER
        for gi, group in enumerate(groups):
            if group == "COLON":
                n = config.COLON_LEDS
                leds = tuple(range(idx, idx + n))
                idx += n
                self._set_colon(leds)
            else:
                d = int(group[1:]) - 1
                order = config.SEGMENT_ORDER
                for si, name in enumerate(order):
                    n = _leds_for(name)
                    leds = list(range(idx, idx + n))
                    if name in config.REVERSED_SEGMENTS:
                        leds.reverse()
                    self.digits[d][Segment.from_name(name)] = tuple(leds)
                    idx += n
                    if si < len(order) - 1:
                        idx += config.GAP_LEDS_BETWEEN_SEGMENTS
            if gi < len(groups) - 1:
                idx += config.GAP_LEDS_BETWEEN_GROUPS
        self.led_count = idx
        self._check()
        self._build_positions()

    def _set_colon(self, leds):
        self.colon_all = leds
        if config.COLON_STYLE == "line" or len(leds) < 2:
            self.colon_upper = leds
            self.colon_lower = leds
            return
        half = len(leds) // 2
        first, second = leds[:half], leds[half:]
        if config.COLON_REVERSED:
            first, second = second, first
        self.colon_upper, self.colon_lower = first, second

    def _check(self):
        for d in range(4):
            for s in range(Segment.COUNT):
                if not self.digits[d][s]:
                    raise ValueError("D%d %s has no LEDs - check CHAIN_ORDER / SEGMENT_ORDER"
                                     % (d + 1, Segment.NAMES[s]))

    def _build_positions(self):
        # Work out each group's left edge in visual units.
        lefts = {}
        x = 0.0
        for g in _VISUAL_ORDER:
            if g == "COLON":
                x += _DIGIT_GAP * 0.5
                lefts[g] = x
                x += _COLON_W + _DIGIT_GAP * 0.5
            else:
                if g != "D1":
                    x += _DIGIT_GAP
                lefts[g] = x
                x += _DIGIT_W
        width = x

        px = bytearray(self.led_count)
        py = bytearray(self.led_count)
        # Visual group of every LED: 0=D1, 1=D2, 2=colon, 3=D3, 4=D4
        grp = bytearray(self.led_count)
        for d in range(4):
            g = d if d < 2 else d + 1
            for s in range(Segment.COUNT):
                for i in self.digits[d][s]:
                    grp[i] = g
        for i in self.colon_all:
            grp[i] = 2
        self.group = grp

        rad = bytearray(self.led_count)
        ang = bytearray(self.led_count)
        maxr = math.sqrt(width * width + _HEIGHT * _HEIGHT) / 2

        def put(i, vx, vy):
            dx, dy = vx - width / 2, vy - _HEIGHT / 2
            rad[i] = min(255, int(math.sqrt(dx * dx + dy * dy) * 255 / maxr))
            ang[i] = int((math.atan2(dy, dx) / (2 * math.pi) + 1.0) * 256) & 255
            px[i] = min(255, max(0, int(vx / width * 255)))
            py[i] = min(255, max(0, int(vy / _HEIGHT * 255)))

        # (x0, y0, x1, y1) of each segment inside a 1 x 2 digit box.
        geom = {
            Segment.TOP: (0, 0, 1, 0),
            Segment.MIDDLE: (0, 1, 1, 1),
            Segment.BOTTOM: (0, 2, 1, 2),
            Segment.TOP_LEFT: (0, 0, 0, 1),
            Segment.BOTTOM_LEFT: (0, 1, 0, 2),
            Segment.TOP_RIGHT: (1, 0, 1, 1),
            Segment.BOTTOM_RIGHT: (1, 1, 1, 2),
        }
        for d in range(4):
            left = lefts["D%d" % (d + 1)]
            for s in range(Segment.COUNT):
                leds = self.digits[d][s]
                x0, y0, x1, y1 = geom[s]
                n = len(leds)
                for k, i in enumerate(leds):
                    t = (k + 0.5) / n
                    put(i, left + x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)

        cx = lefts["COLON"] + _COLON_W / 2
        # The dots sit close to the middle line (y = 1.0), one just above it
        # and one just below, each running top -> bottom.
        for k, i in enumerate(self.colon_upper):
            put(i, cx, 0.55 + 0.4 * k / max(1, len(self.colon_upper) - 1))
        for k, i in enumerate(self.colon_lower):
            put(i, cx, 1.05 + 0.4 * k / max(1, len(self.colon_lower) - 1))
        if self.colon_upper is self.colon_lower:   # line style
            n = len(self.colon_all)
            for k, i in enumerate(self.colon_all):
                put(i, cx, 0.3 + 1.4 * k / max(1, n - 1))

        self.pos_x = px
        self.pos_y = py
        self.rad = rad
        self.ang = ang

        self.pos = bytearray(self.led_count)
        colon = list(self.colon_upper)
        if self.colon_upper is not self.colon_lower:
            colon += self.colon_lower
        for leds in [sorted(i for seg in d for i in seg) for d in self.digits] + [colon]:
            for k, i in enumerate(leds):
                self.pos[i] = k * 256 // len(leds)

        # What leds.py needs to know: one data pin with every LED on it.
        self.n = self.led_count
        self.outputs = [{"pin": config.LED_PIN, "sm": 0, "start": 0,
                         "count": self.led_count, "max_ma": config.MAX_CURRENT_MA}]

    def leds_by_id(self, sid):
        """LED indices for a playground segment id:
        "d<digit 0-3>s<segment 0-6>", "cu" / "cl" (colon dots) or "c" (whole colon)."""
        if sid == "c":
            return self.colon_all
        if sid == "cu":
            return self.colon_upper
        if sid == "cl":
            return self.colon_lower
        if len(sid) == 4 and sid[0] == "d" and sid[2] == "s":
            d, s = int(sid[1]), int(sid[3])
            if 0 <= d < 4 and 0 <= s < Segment.COUNT:
                return self.digits[d][s]
        return None

    def describe_json(self):
        """Layout summary for the web playground."""
        def rng(leds):
            return [min(leds), max(leds), len(leds)] if leds else [0, 0, 0]
        return {
            "led_count": self.led_count,
            "seg_names": Segment.NAMES,
            "digits": [[rng(self.digits[d][s]) for s in range(Segment.COUNT)]
                       for d in range(4)],
            "colon_style": "line" if self.colon_upper is self.colon_lower else "dots",
            "colon_upper": rng(self.colon_upper),
            "colon_lower": rng(self.colon_lower),
            "glyphs": GLYPHS,
        }

    def lit_leds(self, text, colon_upper=False, colon_lower=False):
        """LED indices to light for a 4 character string + colon state."""
        out = []
        for d in range(4):
            ch = text[d] if d < len(text) else " "
            m = glyph(ch)
            if not m:
                continue
            segs = self.digits[d]
            for s in range(Segment.COUNT):
                if m & (1 << s):
                    out.extend(segs[s])
        if colon_upper:
            out.extend(self.colon_upper)
        if colon_lower and self.colon_lower is not self.colon_upper:
            out.extend(self.colon_lower)
        return array("H", out)


# ------------------------------------------------------------------ preview
def ascii_render(text, colon=True):
    """3-line ASCII art of what the display would show."""
    rows = ["", "", ""]
    for d in range(4):
        m = glyph(text[d] if d < len(text) else " ")
        on = lambda s, c: c if m & (1 << s) else " "
        rows[0] += " " + on(_T, "_") + "  "
        rows[1] += on(_TL, "|") + on(_M, "_") + on(_TR, "|") + " "
        rows[2] += on(_BL, "|") + on(_B, "_") + on(_BR, "|") + " "
        if d == 1:
            rows[0] += "  "
            rows[1] += ("o " if colon else "  ")
            rows[2] += ("o " if colon else "  ")
    return "\n".join(rows)


def describe():
    lay = Layout()
    print("Strip length needed: %d LEDs" % lay.led_count)
    for d in range(4):
        print("Digit %d" % (d + 1))
        for s in range(Segment.COUNT):
            leds = lay.digits[d][s]
            lo, hi = min(leds), max(leds)
            print("  %-13s %3d..%3d  (%d LEDs)" % (Segment.NAMES[s], lo, hi, len(leds)))
    print("Colon upper: %s" % (list(lay.colon_upper),))
    print("Colon lower: %s" % (list(lay.colon_lower),))
    return lay


if __name__ == "__main__":
    describe()
    print()
    for sample in ("1234", "0956", "Conn", " AP ", "End "):
        print(ascii_render(sample))
        print()
