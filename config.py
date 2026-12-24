# config.py - hardware / physical layout settings.
#
# This is the ONE file you should need to edit to match how you actually cut,
# lay out and wire the LED strip. Everything else derives from these values.
# Runtime preferences (timezone, colors, 12/24h ...) are set from the web page
# and saved to settings.json on the Pico instead.

# ---------------------------------------------------------------- LED strip
LED_PIN = 0                 # GP0 (physical pin 1) -> 330 ohm -> strip DIN (green)
COLOR_ORDER = "GRB"         # WS2812B colour order, almost always "GRB"
# "auto" = PIO + DMA: the strip is fed in the background, so WiFi and the
# animations don't disturb each other. Falls back to "pio", then "neopixel".
LED_DRIVER = "auto"
TARGET_FPS = 40

# LEDs per segment. Either a single int, or a dict per segment name, e.g.
#   {"TOP": 10, "MIDDLE": 10, "BOTTOM": 10,
#    "TOP_LEFT": 8, "TOP_RIGHT": 8, "BOTTOM_LEFT": 8, "BOTTOM_RIGHT": 8}
LEDS_PER_SEGMENT = 10

# Order the segments are chained along the strip INSIDE each digit.
# Every segment starts at the corner where the previous one ended, so a digit
# needs no long jumpers - only short corner links:
#
#           6 TOP -->
#        ^            |
#   5 TOP_LEFT     7 TOP_RIGHT
#        |            v
#        <-- 4 MIDDLE --  (out -> next digit's start, same height)
#  (in)  |            ^
#   1 BOTTOM_LEFT  3 BOTTOM_RIGHT
#        v            |
#           2 BOTTOM -->
#
# Data enters at the top of BOTTOM_LEFT (left, middle height) and leaves at
# the bottom of TOP_RIGHT (right, middle height), so the link to the next
# digit is just a short horizontal hop.
SEGMENT_ORDER = ("BOTTOM_LEFT", "BOTTOM", "BOTTOM_RIGHT", "MIDDLE",
                 "TOP_LEFT", "TOP", "TOP_RIGHT")

# Segments whose data arrows run "backwards" compared to the natural
# direction (horizontal = left->right, vertical = top->bottom).
# Only matters for gradients / rainbow, never for which LEDs light up.
REVERSED_SEGMENTS = ("BOTTOM_RIGHT", "MIDDLE", "TOP_LEFT")

# Order the groups appear along the data line, starting at the Pico.
# Change this if, for example, you wire digit 4 first.
CHAIN_ORDER = ("D1", "D2", "COLON", "D3", "D4")

# ---------------------------------------------------------------- colon
# Number of LEDs in the colon / divider. All of them blink together.
#   2 dots of 5 LEDs   -> COLON_LEDS = 10, COLON_STYLE = "dots"   (current build)
#   2 dots of 3 LEDs   -> COLON_LEDS = 6,  COLON_STYLE = "dots"
#   a vertical line    -> COLON_LEDS = 20, COLON_STYLE = "line"
COLON_LEDS = 10
# "dots": first half of the colon LEDs = upper dot, second half = lower dot
#         (only affects gradients and the playground picture).
# "line": all colon LEDs act as one bar.
COLON_STYLE = "dots"
# Which dot the data reaches first.
#   False: upper dot first, then lower dot.
#   True:  lower dot first, then upper dot (current build: D2 -> top of the
#          lower dot, down through it, jumper up to the top of the upper dot,
#          down through it, then on to D3).
# Each dot's LEDs are assumed to run top -> bottom.
COLON_REVERSED = True

# ---------------------------------------------------------------- spacing
# LEDs physically skipped (left dark) - useful if you BEND the strip around
# corners instead of cutting it. Leave at 0 when using wire jumpers.
START_OFFSET = 0                 # LEDs before the first group
GAP_LEDS_BETWEEN_SEGMENTS = 0    # dark LEDs between segments inside a digit
GAP_LEDS_BETWEEN_GROUPS = 0      # dark LEDs between digits / colon

# ---------------------------------------------------------------- power
# The firmware estimates current draw and dims everything if it would go
# over this budget. WS2812B ~ 20 mA per colour channel at full brightness.
# With a 5V 10A PSU keep some headroom for the Pico + losses.
MAX_CURRENT_MA = 8000
MA_PER_CHANNEL = 20
IDLE_MA_PER_LED = 1
DEFAULT_MAX_MA = MAX_CURRENT_MA

# While starting up (WiFi + time) show "8888" with a rainbow that sweeps in from
# the left and keeps flowing to the right. Also a handy check for dead segments.
BOOT_ANIMATION = True
INTRO_SWEEP_MS = 1800            # time the rainbow takes to cross the clock
BOOT_RAINBOW_SPEED = 8           # how fast it flows (patterns use 1..10)
BOOT_MIN_MS = 3000               # show it at least this long

# ---------------------------------------------------------------- network
# The standard name. Give each Pico its own on its web page ("Name"), not here:
# an update would put this back.
DEVICE_NAME = "RGB Clock"        # in Home Assistant
HOSTNAME = "rgbclock"            # http://rgbclock.local once on WiFi
AP_SSID = "RGB-Clock-Setup"      # network broadcast when not configured
AP_PASSWORD = "rgbclock"         # >= 8 chars, or "" for an open network
WIFI_COUNTRY = "US"              # 2-letter regulatory country code, or None
WIFI_CONNECT_TIMEOUT_S = 20
WIFI_LOST_GRACE_S = 60           # WiFi dropped: keep retrying this long before
                                 # opening the setup network as well
WIFI_RETRY_S = 45                # in setup mode, try the saved WiFi this often, for ever
PORTAL_BUSY_S = 90               # ...but not while someone is using the setup page
AP_LINGER_S = 60                 # keep the setup network up this long after it worked

# Reboot automatically (~8 s) if the program ever freezes. Only active when
# running from the PSU with no USB cable, so uploads are never interrupted.
# Crashes and watchdog reboots are written to crash.log on the Pico.
WATCHDOG = True

NTP_HOST = "pool.ntp.org"
NTP_RESYNC_S = 6 * 3600

# ---------------------------------------------------------------- updates
# Public GitHub repo with this folder's files at the top level, as "user/repo".
# The Pico compares itself with this branch and updates from the web page or
# Home Assistant, only when you press the button.
GITHUB_REPO = "dwarakhnv/pico-rgb-clock"
GITHUB_BRANCH = "main"
UPDATE_CHECK_CERT = True         # make sure it really is GitHub answering
