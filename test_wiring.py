# test_wiring.py - step through every segment so you can check the wiring.
#
# Run it from Thonny / mpremote (it does NOT run on boot):
#     mpremote run test_wiring.py
#
# Each segment lights up in turn and its name is printed. If the wrong part
# of the clock lights up, fix SEGMENT_ORDER / CHAIN_ORDER / LEDS_PER_SEGMENT
# in config.py. Ctrl+C to stop.

import time
from display import ClockDisplay
from segment_mapping import Segment

STEP_S = 1.0
COLOR = (0, 80, 255)

d = ClockDisplay()
lay = d.layout
np = d.np
print("Strip length:", lay.led_count)


def light(leds, label):
    np.fill((0, 0, 0))
    for i in leds:
        np[i] = COLOR
    # first LED of the run in red so you can see the data direction
    if leds:
        np[min(leds)] = (255, 0, 0)
    np.write()
    print("%-22s LEDs %d..%d" % (label, min(leds), max(leds)))
    time.sleep(STEP_S)


try:
    while True:
        for dig in range(4):
            for s in range(Segment.COUNT):
                light(lay.digits[dig][s], "D%d %s" % (dig + 1, Segment.NAMES[s]))
        light(lay.colon_upper, "COLON upper")
        light(lay.colon_lower, "COLON lower")
        for n in "0123456789":
            d.show_paint([(lay.lit_leds(n * 4, True, True), COLOR)])
            print("all digits:", n)
            time.sleep(STEP_S)
finally:
    d.clear()
