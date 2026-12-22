# SoundMask Pro — Shopping List / Bill of Materials

> Links below are direct product references with tracking parameters removed. No affiliate links are used. Verify part dimensions, pin labels, voltage ratings, and clearances against the [fit guide](docs/SoundMask-Fit-Guide.pdf) and [wiring sheets](docs/SoundMask-Color-Wiring.pdf) before ordering or assembling.

## Core Electronics & Audio

| Qty | Item | Link / Spec | Notes |
|---|---|---|---|
| 1 | **Speakers (to cannibalize)** | [amazon.com/dp/B073WY1LX8](https://www.amazon.com/dp/B073WY1LX8) | Drivers + amp board extracted for the v4 twin driver bays |
| 1 | **Raspberry Pi 3B or newer** | Any Pi 3B, 3B+, 4, or 5 | Pi Zero 2 W also works (add a USB audio DAC since it lacks a 3.5 mm jack) |
| 1 | **MicroSD card** | 16 GB or 32 GB, Class 10 / A1 | For Raspberry Pi OS Lite (64-bit) |
| 1 | **Small USB charger** | 5 V (2.5 A+ for Pi 3B, 3 A+ for Pi 4, 5 A for Pi 5) | Sized to fit the 84 × 70 × 32 mm power bay with receptacle |
| 1 | **Power cord / AC receptacle** | [amazon.com/dp/B075RH52LW](https://www.amazon.com/dp/B075RH52LW) | Confirm connector body + strain relief clearances in the base |
| 1 | **Momentary push button switch** | [amazon.com/dp/B09VYRTTK4](https://www.amazon.com/dp/B09VYRTTK4) | 12 mm barrel, normally-open dry contact (Pi OS shutdown/wake, **not** mains power) |
| 1 | **In-line 3.5 mm volume controller (Volbox)** | `15.07 × 36.35 × 44.24 mm`, centered `12.355 mm` knob | Fits integral front cover sleeve *(missing from starter list)* |

## Backlit Logo Lighting (Optional — Skip for Audio-Only Build)

| Qty | Item | Link / Spec | Notes |
|---|---|---|---|
| 1 | **ESP32-C3 SuperMini** | [amazon.com/dp/B0FB39SRR6](https://www.amazon.com/dp/B0FB39SRR6) | USB serial light controller (`GPIO8` data, `115200` baud) |
| 1 | **SN74AHCT125N level shifter** | [amazon.com/dp/B0HFCFVQRD](https://www.amazon.com/dp/B0HFCFVQRD) | DIP-14 3.3 V → 5 V logic buffer *(strongly recommended for flicker-free WS2812B)* |
| 1 | **109-LED WS2812B 7-ring concentric matrix** | `132.08 mm` OD, 5 V addressable RGB, 4× M3 ears on `102 mm` square | *(missing from starter list)* — set **109 LEDs** in Session Lights |
| 1 | **330 Ω resistor** | 1/4 W axial | Placed in series right at the first LED `DIN` pad |
| 1 | **0.1 µF ceramic capacitor (`104`)** | Bypass cap | Placed across `SN74AHCT125N` pin 14 (`+5 V`) and pin 7 (`GND`) |
| 1 | **1000 µF electrolytic capacitor** *(recommended)* | 6.3 V or 10 V | Across LED matrix `5 V` / `GND` for inrush smoothing |
| 1 | **Mini solderless breadboard or perfboard** | Half/mini + hookup wire | Holds `SN74AHCT125N`, bypass cap, and jumpers (no printed mount in v4 STL) |

## Cables & Connectors

| Qty | Item | Notes |
|---|---|---|
| 1 | **Short USB-A to USB-C *data* cable** | Pi USB-A → ESP32-C3 USB-C (**must be a data cable**, not charge-only) |
| 1 | **USB power cable for the Pi** | Micro-USB (Pi 3B) or USB-C (Pi 4/5) matching your charger |
| 1–2 | **Low-profile right-angle 3.5 mm TRS audio cables** | Straight 20 mm plug bodies leave only `4.76 mm` clearance behind the Volbox |
| 1 set | **Dupont jumper wires + 22 AWG hookup wire** | Pi physical pins 5 & 6 → momentary switch + logic/power rails |
| 2 | **Lever-nut splices (e.g., Wago 221-413)** | Safe dedicated `5 V` / `GND` distribution for the 109-LED matrix (don't run LED supply current through the breadboard or ESP32) |

## Enclosure Hardware & 3D Printing Filament

| Qty | Item | Notes |
|---|---|---|
| 20 | **M3 heat-set threaded inserts** | Verify against the `4.35 mm` CAD bore before pressing (6 closure, 8 driver, 2 Volbox, 4 LED clips) |
| 6 | **M3 closure screws** | Attach cover to base |
| 8 | **M3 driver screws** | Mount twin speakers to cover |
| 2 | **M3 × 6 mm screws + 12 mm OD × 1 mm washers** | Rear Volbox retainer |
| 4 | **M3 screws + insulating clips/tabs** | Retain LED matrix ears (avoid shorting solder pads) |
| 2–4 | **Zip ties / cable ties** | Strap charger & receptacle to base power-bay supports |
| 1 pack | **Small removable adhesive tabs / dots** | Secure `129.2 × 1.6 mm` diffuser around outer rim (away from stencil cutouts) |
| 1 spool | **Matte dark/black PLA or PETG** | For `SoundMask-Base.stl` and `SoundMask-Cover.stl` (`218 × 218 × 76 mm`) |
| 1 spool | **Translucent white PETG** *(or cut acrylic sheet)* | For `SoundMask-Diffuser.stl` (`129.2 × 1.6 mm` disk) |

## Optional Upgrades

- **USB audio adapter / DAC** — eliminates hiss on the Pi 3B's built-in 3.5 mm jack (and required on Pi Zero 2 W).
- **14-pin DIP socket** — if soldering the `SN74AHCT125N` to perfboard so the chip remains replaceable.
- **Acoustic foam / closed-cell gasket tape** — seal driver flanges and well rims cleanly against the cover.
