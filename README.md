# CLOCK LED
- Raspberry Pi Pico 2 W
- WS2812b LED Strip lights - 300 LEDs
- Data driven directly from GP0 at 3.3 V (tested OK). An SN74AHCT125N level shifter is an optional fallback, see WIRING.md section 6.
- DC 5V 10A Power Supply
- Using a 4 digit - 7 segment per digit setup with a line after the 2nd digit to use as a colon or as a divider if needed. 

## Functions
1. Pico when not connected to WiFi to broadcast it's own wifi network to show a HTML page to intake WIFI details. 
2. Pico when connected to WiFi to have a webpage HTML servable which has a list of options. 
    - Timezone, Time Format (24H/12H), Timer (MM:SS), Stop Watch (MM:SS), color profile (solid / gradient / 22 animated patterns), animation speed, and a Playground to light individual segments for testing.
3. **Favourites** (up to 20): each keeps a pattern, its colours and its speed. **New favourite** starts from the current look, **Edit** changes one.
4. **Night mode** has its own brightness, pattern, speed and colours, or keeps the daytime pattern and only dims. Changes made while it is on last until it ends. The button switches it by hand until the schedule next starts or ends.
5. **Cycle mode** switches between a list of patterns and favourites, every X minutes or hours. Something you pick by hand stays for one full turn, then the cycle carries on. It waits during night mode, in the playground and while the display is off.

6. **Always On**: while ticked, nothing turns the display off: not Home Assistant, not Google, not the Power button, not night mode. Untick it on the web page to be able to turn it off again. Only the web page can change it.

## Wiring
See [WIRING.md](WIRING.md) (ASCII diagrams + a Mermaid diagram).

## Files (copy all `.py` files and the `www` folder to the Pico's root)
| File | Purpose |
|---|---|
| `config.py` | **Edit this**: LED pin, LEDs per segment, wiring order, colon size, power budget, AP name/password |
| `segment_mapping.py` | Builds the LED index tables + 7-segment font from `config.py`. Run `python segment_mapping.py` on your PC to preview the layout |
| `display.py` | The colour patterns, and drawing text with them |
| `leds.py` / `fast.py` | WS2812B driver (same files as the NanoPixel): smoothing, brightness, current limiting, background output |
| `clock_app.py` | Clock, timer, stopwatch, status messages, favourites, night mode, cycle mode |
| `timekeeping.py` | NTP sync, timezone table, US/EU/AU/NZ daylight-saving rules |
| `settings.py` | Saves preferences (`settings.json`) and WiFi credentials (`wifi.json`) |
| `naming.py` | The name of this Pico: `.local` address and Home Assistant |
| `wifi_manager.py` | Joins WiFi, or broadcasts a setup network with a captive-portal DNS |
| `ha_link.py` / `homeassistant.py` | Home Assistant: MQTT client + auto-discovery / what the clock offers |
| `boot.py` / `updater.py` / `ca_certs.py` | GitHub updates: safe swap at start-up, download, GitHub's certificates |
| `web_server.py` / `www/index.html` | Setup page and JSON API / control page |
| `main.py` | Runs on boot and ties it all together |
| `test_wiring.py` | Run manually to light each segment in turn and check the wiring |

## Getting it onto the Pico
1. Hold **BOOTSEL**, plug the Pico 2 W into USB, and drag the **MicroPython UF2 for
   "Raspberry Pi Pico 2 W"** (from micropython.org/download/RPI_PICO2_W) onto the
   `RP2350` drive.
2. In VS Code install the **MicroPico** extension (`paulober.pico-w-go`), open the
   `clock_led` folder, and use *MicroPico: Upload project to Pico*.
3. First power-up with the strip: run `test_wiring.py` and check each segment lights
   where it says. Fix `config.py` if not.

## First boot
1. The clock stays dark for a moment while it loads. Then a rainbow sweeps in from the left over `8888` and keeps flowing while it starts up, followed by ` AP ` (no WiFi saved yet).
2. On your phone join **RGB-Clock-Setup** (password `rgbclock`). The setup page should
   pop up; otherwise open http://192.168.4.1.
3. Pick your network, enter the password, save. The clock joins it and shows
   `IP` and the last number of its IP address (e.g. `42`).
4. Open `http://<your-network>.42` (or http://rgbclock.local) for the control page.

If the saved WiFi is unreachable (e.g. router still booting after a power cut) the
clock opens the setup network and keeps retrying the saved one every 45 seconds.
Until the time has synced from the internet the clock shows `--:--`.

If the WiFi drops later, the clock keeps showing the time, retries for as long as it
takes, and opens the setup network too after a minute, in case the details changed.

## Home Assistant (and Google Home)

1. On the server, in the `HomeAssistant_Docker` folder, add a broker login for the clock:
   ```bash
   docker compose run --rm mosquitto mosquitto_passwd /mosquitto/data/passwd rgbclock
   ```
   ```bash
   docker compose restart mosquitto
   ```
2. On the clock's web page, **Home Assistant**: enter the server's IP address, port
   1883, user `rgbclock` and that password. **RGB Clock** then appears in Home Assistant.
3. Google Home gets it from Home Assistant, not from the clock.

Home Assistant gets: on/off, brightness, colour, pattern, speed, display mode, night
mode, cycle mode and its interval, timer, stopwatch, scenes such as *Clock timer 5
minutes*, a scene per favourite (*Clock Movie Night*), and firmware updates.

In Google Home, cycle mode and night mode are switches and favourites are scenes, once
they are shared with Google and synced. Google has no number controls, so the cycle
interval is only in Home Assistant and on the clock's page.

## Several Picos on one network

Give each its own **Name** on its web page, e.g. *Kitchen Clock*. That one name is
used for the address (`http://kitchen-clock.local`) and for the device in Home
Assistant. Its scenes start with it too. It is kept in `name.json` on the Pico, so
updates don't touch it. Two new Picos running this project both start as
`rgbclock.local`: open them by IP address first and name them.

Give the Pico a fixed address in your router as well: `.local` names don't work on
every device and network, the IP address does.

## Updating from GitHub

The files of this folder are the top level of a **public** GitHub repo, named in
`config.py` (`GITHUB_REPO = "user/repo"`). To update: push to `main`, then press
**Check for updates** → **Update now** on the web page, or **Install** in Home
Assistant. The Pico never checks or updates by itself, so Home Assistant only shows
an update after you pressed **Check for updates**.

- A check downloads the repo as one compressed file (about 90 KB) and compares every
  program file by checksum. **Update now** installs only what differs, from that file.
- Each check is 1 request to GitHub, or 2 when there is an update (the second gets its
  description). The page shows when the last check was, and how many there have been.
- `boot.py` swaps the files in at the restart. The new version must run without
  errors and be on WiFi for 30 seconds within 3 minutes. If it doesn't manage that in
  two starts, the old version is put back.
- Never updated this way: `boot.py`,
  MicroPython itself, and `wifi.json` / `mqtt.json` / `settings.json` / `name.json`, which stay on
  the Pico and must never be committed.
- Files deleted from the repo stay on the Pico, unused.
- Editing `config.py` on the Pico only? The next update overwrites it. Change it in
  the repo.
