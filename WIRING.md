# Wiring - RGB LED Clock

Parts: Raspberry Pi Pico 2 W, WS2812B strip (300 LEDs), 5V 10A PSU.
Recommended extras: **330 Ω resistor** (data line), **1000 µF ≥10 V electrolytic
capacitor**, **1N5817 (or similar) Schottky diode**, 18 AWG wire for power.

The Pico drives the strip's data line **directly from GP0 (3.3 V)**. This was tested
and works with this strip. If you ever get flicker or random colours, see
[section 6](#6-fallback-74ahct125-level-shifter) for the level-shifter fallback.

## 1. Overview

```
                 +5V (18 AWG) ===+===========================+
                 |               |  (separate wire pair      |  (optional: D2, D4 too)
 +-----------+   |               |   from the PSU terminals) |
 | 5V 10A    |+  |  +---------+  |                           |
 | PSU       |---+->| 1N5817  |--|--> Pico VSYS (pin 39)     |
 |           |-  |  +---------+  |                           |
 +-----------+   |               |                           |
       |         +-[1000uF +]-+  |                           |
       |                      |  |                           |
       |                    +-+--+--------+   +-------+   +--+--------+   +-------+
       |                    | D1          |-->|  D2   |-->| D3        |-->|  D4   |
       |                    | +5V DIN GND |   |       | : | +5V   GND |   |       |
       |                    +--+---+---+--+   +-------+   +--+-----+--+   +-------+
       |                       |   ^   |     data only        |     |
 GND (18 AWG) =================+===|===+======================+=====+
       |                           |      (green data wire runs digit to digit;
       +--> Pico GND (pin 38)      |       power comes straight from the PSU)
                                   |
 Pico GP0 (pin 1) ---[330 ohm]-----+
```

Your tested hookup, using the strip's own 3-wire input lead:

| Strip wire | Goes to |
|---|---|
| Red (+5V) | Pico **VSYS** (pin 39), through the 1N5817 diode (see below) |
| Green (DIN) | Pico **GP0** (pin 1), through the 330 Ω resistor |
| White (GND) | Pico **GND** (pin 38) |

- **Every GND is common**: PSU −, Pico GND and strip GND must all connect.
- The PSU feeds the strip's +5V/GND **directly** with thick wire. Don't run
  the strip's power through the Pico. The red wire to VSYS only powers the Pico itself.
- Power is **injected**: a separate +5V / GND pair runs from the PSU terminals to
  D1 and another to D3 (ideally to every digit). If you feed everything from one
  end, white fades to yellow/green along the clock because the thin strip copper
  and corner jumpers drop the voltage and blue/green lose brightness first.
  - Run each pair **straight from the PSU**, not daisy-chained from D1.
  - **GND must stay common** everywhere. The +5V link between D2 and D3 can stay
    connected (same PSU) or be cut; both work.
  - The green data wire still runs D1 -> D2 -> colon -> D3 -> D4, unchanged.
  - Check: with all digits white, the voltage at D4's +5V/GND should be above about 4.6 V.
- The 1000 µF cap goes across +5V / GND right where power enters the strip
  (watch the polarity: the stripe on the cap is −).

### Why still add the resistor and diode?

- **330 Ω on the data line**: protects GP0 and the first LED from the
  current spike when power is connected. Put it close to the strip's DIN.
- **1N5817 on VSYS**: without it, plugging in USB while the PSU is *off* lets
  your computer's USB port try to power the whole strip through the Pico. The diode
  lets you leave USB plugged in (for Thonny / mpremote) safely.

### Keeping direct 3.3 V data reliable

WS2812B officially wants about 3.5 V for a logic "high" at 5 V supply, so 3.3 V
works on the edge. It usually works fine (as your test showed). To keep it that way:

- Keep the GP0 -> DIN wire **short** (< 30 cm), with GND running alongside it.

## 2. Raspberry Pi Pico 2 W pins used

```
                    USB
               +----[ ]----+
  GP0      1 --|           |-- 40  VBUS
   ^       2 --|           |-- 39  VSYS   <-- +5V (red) via 1N5817 diode
   |       3 --|  PICO 2 W |-- 38  GND    <-- GND (white), common with PSU
   |           |           |-- 37  3V3_EN
   |           |           |-- 36  3V3(OUT)   (do NOT connect 5V here)
   +-- data (green) to strip DIN via 330 ohm
```

## 3. LED chain order (what config.py expects by default)

Data flows: Pico -> D1 -> D2 -> COLON -> D3 -> D4 (`CHAIN_ORDER`).

### Inside one digit

Every segment starts at the corner where the previous one ended, so there are
**no long jumpers inside a digit**. Each corner needs only a short 3-wire link,
or you can bend the strip around it instead (see the gap settings in `config.py`).
Arrows show the DIN->DOUT direction printed on the strip:

```
                 6. TOP
             +----------->+
             ^            |
  5. TOP_LEFT|            | 7. TOP_RIGHT
     (up)    |            v    (down)
             +<-----------+ ---> OUT (to next digit)
  IN ------> |  4. MIDDLE ^
             | (right to  |
  1. BOTTOM_ |   left)    | 3. BOTTOM_RIGHT
     LEFT    v            |    (up)
     (down)  +----------->+
                 2. BOTTOM
```

| Step | Segment | Runs | Starts at | Ends at |
|---|---|---|---|---|
| 1 | BOTTOM_LEFT | down | left, middle (**IN**) | bottom-left corner |
| 2 | BOTTOM | left -> right | bottom-left | bottom-right |
| 3 | BOTTOM_RIGHT | up | bottom-right | right, middle |
| 4 | MIDDLE | right -> left | right, middle | left, middle |
| 5 | TOP_LEFT | up | left, middle | top-left corner |
| 6 | TOP | left -> right | top-left | top-right |
| 7 | TOP_RIGHT | down | top-right | right, middle (**OUT**) |

The middle-left corner is used twice (step 1 starts there, step 4 ends there).
Two pieces of strip meet at that point, which is normal.

### Between digits

Each digit's OUT is at the right, middle height, and the next digit's IN is at the left,
middle height. So the link between digits is a **short horizontal hop**, only as wide
as the gap between them:

```
    D1             D2                                  D3             D4
 +------+       +------+                            +------+       +------+
 |      |       |      |   +----> [6]  upper dot    |      |       |      |
 |      |       |      |   |      [7]  (LEDs run    |      |       |      |
 |      |       |      |   |      [8]   down)       |      |       |      |
 |      |       |      |   |      [9]               |      |       |      |
>IN----OUT---->IN----OUT-+ |      [10] ------------->IN----OUT---->IN----OUT
 |      |       |      | | |  - - - - - - middle line - - -  |       |      |
 |      |       |      | +-|----> [1]  lower dot    |      |       |      |
 |      |       |      |   |      [2]  (LEDs run    |      |       |      |
 |      |       |      |   |      [3]   down)       |      |       |      |
 |      |       |      |   |      [4]               |      |       |      |
 +------+       +------+   +----- [5]               +------+       +------+
                         jumper: [5] up to [6]
```

**Colon (current build):** both dots sit close to the middle line, one just above
it and one just below. D2's OUT goes to the **top of the lower dot** (LEDs 1-5,
running down), then a jumper goes up to the **top of the upper dot** (LEDs 6-10,
running down), then on to D3's IN. This is `COLON_REVERSED = True` in `config.py`.
All 10 LEDs blink together. For upper-dot-first wiring set `COLON_REVERSED = False`.
For a single bar instead of dots, set `COLON_STYLE = "line"`.

With 10 LEDs per segment: 70 LEDs per digit, 4 digits = 280, + 10 colon (2 dots of 5) = **290 LEDs**
(or exactly 300 with a 20-LED colon line).

Each link between cut pieces needs **3 wires**: +5V, DATA (DOUT -> DIN), GND.

If you wire it differently, just change `SEGMENT_ORDER`, `REVERSED_SEGMENTS` and
`CHAIN_ORDER` in `config.py`, then check with `python segment_mapping.py` and
`test_wiring.py`.

## 4. Same thing as a diagram (Mermaid)

View with the VS Code extension **"Markdown Preview Mermaid Support"**
(`bierner.markdown-mermaid`), then open this file and press `Ctrl+Shift+V`.

```mermaid
flowchart LR
    PSU["5V 10A PSU"]
    D["1N5817 Schottky"]
    PICO["Pico 2 W"]
    R["330 Ω"]
    C["1000 µF cap"]
    S1["D1 → D2"]
    S2["COLON<br/>lower dot → upper dot"]
    S3["D3 → D4"]

    PSU -- "+5V (red)" --> D -- "VSYS pin 39" --> PICO
    PSU -- "+5V / GND pair" --> C --> S1
    PSU -- "+5V / GND pair (inject)" --> S3
    PICO -- "GP0 pin 1 (green)" --> R -- "DIN" --> S1
    S1 -- "DOUT→DIN" --> S2 -- "DOUT→DIN" --> S3
    PSU -. "GND common (white): Pico pin 38, strip GND" .- PICO
```

## 5. Power notes

- 290 LEDs at full white could draw ~17 A - more than the PSU. The firmware
  estimates current and caps it at `MAX_CURRENT_MA` (8 A) in `config.py`.
  Normal clock digits at 40% brightness draw well under 2 A.
- Use 18 AWG (or thicker) for PSU -> strip power wires; the thin jumpers between
  segments are fine because each only carries one digit's current.
- Add an inline fuse (10 A) on the PSU +5V output if you can.
- **Never connect the strip's +5V to the Pico 3V3 pin.**

## 6. Fallback: 74AHCT125 level shifter

Only needed if the strip flickers, shows random colours, or the first LED misbehaves
(more likely with a long data wire, a cold room, or a PSU set above 5 V). It goes
between GP0 and the strip's DIN; nothing in the code changes.

```
                 SN74AHCT125N (top view, notch up)
                       +----\__/----+
     GND --------  1OE |1         14| VCC  ---- +5V  (+0.1uF to GND)
  Pico GP0 ------  1A  |2         13| 4OE  ---- +5V   (unused gate: disabled)
  330R -> DIN ---  1Y  |3         12| 4A   ---- GND
     +5V --------  2OE |4         11| 4Y        (leave open)
     GND --------  2A  |5         10| 3OE  ---- +5V
       (open)      2Y  |6          9| 3A   ---- GND
     GND --------  GND |7          8| 3Y        (leave open)
                       +------------+
```

- **1OE (pin 1) must be tied to GND**. The output enable is active LOW.
- Unused gates: OE to +5V (disabled), A inputs to GND (not floating).
