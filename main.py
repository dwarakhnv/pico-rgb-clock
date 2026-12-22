# main.py - runs automatically when the Pico boots.
#
#   1. everything slow is loaded, then the start-up rainbow sweeps in. (Loading
#      it during the rainbow would make that stutter.)
#   2. saved WiFi?  -> join it and get the time
#      otherwise    -> open the "RGB-Clock-Setup" network with the setup page
#   3. background tasks keep WiFi alive, fall back to setup, and rejoin. The
#      clock keeps ticking throughout.
#   4. extras: GitHub updates and Home Assistant
# Every step prints a "[boot]" line, visible in the MicroPico terminal.

import asyncio
import gc
import sys
import machine
import config
import settings
import timekeeping
from timekeeping import ticks_ms, ticks_diff
from display import ClockDisplay
from clock_app import ClockApp

LOG_FILE = "crash.log"


def log(msg, exc=None):
    """Print, and append to crash.log so problems can be read later even when
    no USB terminal was attached (open crash.log from MicroPico)."""
    print(msg)
    if exc is not None:
        sys.print_exception(exc)
    try:
        import os
        with open(LOG_FILE, "a") as f:
            if timekeeping.synced:
                import time
                t = time.gmtime()
                f.write("[%04d-%02d-%02d %02d:%02d UTC] " % t[:5])
            f.write(msg + "\n")
            if exc is not None:
                sys.print_exception(exc, f)
        # keep the log small
        if os.stat(LOG_FILE)[6] > 8000:
            os.remove(LOG_FILE)
    except Exception:
        pass


def usb_connected():
    """True when USB power is present (Pico W / 2 W sense VBUS on WL_GPIO2)."""
    try:
        return bool(machine.Pin("WL_GPIO2", machine.Pin.IN).value())
    except Exception:
        return True          # unknown -> behave as if a computer is attached


# Hardware watchdog: if the program stops (freeze, crash, hard lock-up) the
# Pico reboots by itself after ~8 s. Only armed when running from the PSU
# without USB, because a watchdog would also reboot the board while MicroPico
# has it stopped for an upload.
wdt = None


def arm_watchdog():
    global wdt
    if not getattr(config, "WATCHDOG", True):
        return
    if usb_connected():
        print("[boot] USB present: watchdog not armed")
        return
    wdt = machine.WDT(timeout=8000)
    print("[boot] watchdog armed")


render_errors = 0


async def render_loop(app):
    global render_errors
    frame_ms = 1000 // config.TARGET_FPS
    while True:
        t0 = ticks_ms()
        try:
            app.tick()
        except Exception as e:      # never let a drawing bug kill the clock
            render_errors += 1
            if render_errors <= 3:
                log("render error: %r" % e, e)
        if wdt:
            wdt.feed()
        await asyncio.sleep_ms(max(1, frame_ms - ticks_diff(ticks_ms(), t0)))


def preload():
    """Load the rest of the program and switch the WiFi chip on. Returns the
    WifiManager, or None: a problem here must not stop the LEDs from starting."""
    wifi = None
    try:
        from wifi_manager import WifiManager
        wifi = WifiManager(log=log)
        wifi.sta.active(True)
    except Exception as e:
        log("WiFi failed to start: %r" % e, e)
    for name in ("web_server", "ha_link", "homeassistant", "updater"):
        if wdt:
            wdt.feed()
        try:
            __import__(name)
        except Exception as e:
            log("%s failed to load: %r" % (name, e), e)
    gc.collect()
    if wdt:
        wdt.feed()
    return wifi


async def main():
    print("[boot] RGB Clock starting")
    if machine.reset_cause() == machine.WDT_RESET:
        # The chip reports an ordinary software restart the same way.
        log("restarted by the program (reboot button, update, crash) or the watchdog")
    else:
        log("started after power was off or dipped (or the reset pin)")
    s = settings.load()
    display = ClockDisplay()
    app = ClockApp(display, s)
    o = display.strips.outputs[0]
    print("[boot] strip: %d LEDs on GP%d (%s), smooth %s" % (
        o.count, o.pin, o.driver, "on" if display.strips.smooth else "OFF"))
    if o.error:
        log("LED driver note: %s" % o.error)

    arm_watchdog()
    wifi = preload()
    app.booting = config.BOOT_ANIMATION
    started = ticks_ms()
    asyncio.create_task(render_loop(app))
    # Joining WiFi blocks for a moment here and there: let the sweep finish first.
    if app.booting:
        await asyncio.sleep_ms(config.INTRO_SWEEP_MS + 200)

    from web_server import WebServer
    if wifi is None:
        from wifi_manager import WifiManager
        wifi = WifiManager(log=log)
    creds = settings.load_wifi()
    print("[boot] saved WiFi:", creds[0] if creds else "none")
    ip = await wifi.boot()
    asyncio.create_task(timekeeping.run(lambda: wifi.state == "connected",
                                        config.NTP_HOST, config.NTP_RESYNC_S))
    await WebServer(app, wifi).start()
    asyncio.create_task(wifi.supervise())
    if ip:
        for _ in range(80):             # up to 8 s for the time to arrive
            if timekeeping.synced:
                break
            await asyncio.sleep_ms(100)

    # Keep the boot rainbow up for at least BOOT_MIN_MS, then hand over.
    left = config.BOOT_MIN_MS - ticks_diff(ticks_ms(), started)
    if left > 0:
        await asyncio.sleep_ms(left)
    app.wifi = wifi                     # shows " AP " or the IP address from here
    app.boot_done()

    # Extras: never in the way of the clock
    try:
        from updater import Updater
        app.updater = Updater(lambda: wifi.state == "connected", app.flush,
                              lambda: app.settings["tz"])
        asyncio.create_task(app.updater.run(lambda: render_errors == 0))
        print("[boot] firmware:", app.updater.installed_name())
    except Exception as e:
        log("updater failed to start: %r" % e, e)
    try:
        from homeassistant import HomeAssistant
        app.ha = HomeAssistant(app, wifi, app.updater)
        asyncio.create_task(app.ha.run())
        print("[boot] Home Assistant:", app.ha.cfg["host"] if app.ha.cfg else "not set up")
    except Exception as e:
        log("Home Assistant link failed to start: %r" % e, e)
    print("[boot] ready")

    while True:
        gc.collect()
        await asyncio.sleep(10)


try:
    asyncio.run(main())
except KeyboardInterrupt:
    # Ctrl+C / MicroPico stopping the program for an upload: stay in the REPL.
    print("stopped")
except Exception as e:
    log("CRASH: %r" % e, e)
    # On USB, stay in the REPL so MicroPico can connect and you can see the
    # error. On the PSU alone, reboot and try again.
    if not usb_connected():
        machine.reset()
finally:
    asyncio.new_event_loop()
