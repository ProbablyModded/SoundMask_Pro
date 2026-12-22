# SoundMask Pro — Shopping List / Bill of Materials

> All product links below are clean direct references with tracking parameters removed. No affiliate links are used. Verify part dimensions, pin labels, voltage ratings, and clearances against the [fit guide](docs/SoundMask-Fit-Guide.pdf) and [wiring sheets](docs/SoundMask-Color-Wiring.pdf) before ordering or assembling.
>
> **Cost estimates** below are approximate USD ranges (retail pricing fluctuates). Many electronics, fastener, and filament items are sold in multi-packs or 1 kg spools, so your **first unit** costs more up front while **additional units** reuse the leftovers.

## Estimated Build Cost Summary (Approx. USD)

| Build Configuration | First Unit (buying full packs & spools) | Per Additional Unit (material used) |
|---|---|---|
| **Audio-Only Build** *(no LEDs / ESP32-C3)* | **~$115–$195** | **~$75–$125** |
| **Full Backlit v4 Build** *(with ESP32-C3 + 109-LED logo)* | **~$175–$310** *(typical ~$215–$255)* | **~$110–$165** |

*(Add ~$10–$15 if you add a USB audio DAC; Pi Zero 2 W lowers the SBC line item to ~$15 while requiring a USB DAC.)*

---

## Core Electronics & Audio

| Qty | Item | Link / Spec | Est. Cost | Notes |
|---|---|---|---|---|
| 1 | **Speakers (to cannibalize)** | [amazon.com/dp/B073WY1LX8](https://www.amazon.com/dp/B073WY1LX8) | ~$14–$20 | Drivers + amp board extracted for the v4 twin driver bays |
| 1 | **Raspberry Pi 3B or newer** | Pi 3B / 3B+ / 4 / 5 | ~$35–$55 | **Pi 5 & Pi Zero 2 W lack a 3.5 mm jack** — add a USB audio DAC |
| 1 | **MicroSD card** *(needed)* | **16–32 GB, Class 10 / A1** (supply your own) | ~$6–$10 | Required for Raspberry Pi OS Lite (64-bit) |
| 1 | **Small USB charger** | 5 V (2.5 A+ Pi 3B, 3 A+ Pi 4, 5 A Pi 5) | ~$8–$15 | Sized to fit the `84 × 70 × 32 mm` power bay with receptacle |
| 1 | **Power cord / AC receptacle** | [amazon.com/dp/B075RH52LW](https://www.amazon.com/dp/B075RH52LW) | ~$8–$12 | Confirm connector body & strain relief clearances in base |
| 1 | **Momentary push button switch** | [amazon.com/dp/B09VYRTTK4](https://www.amazon.com/dp/B09VYRTTK4) | ~$6–$10 | 12 mm barrel, normally-open dry contact (Pi OS shutdown/wake, **not** mains power) |
| 1 | **Volbox 3.5 mm volume controller** | [amazon.com/dp/B071VL2GF8](https://www.amazon.com/dp/B071VL2GF8) | ~$15–$20 | Mounts in integral cover sleeve (`15.07 × 36.35 × 44.24 mm`, centered `12.355 mm` knob) |
| | **Core Subtotal** | | **~$92–$142** | |

## Backlit Logo Lighting *(Optional — Skip for Audio-Only Build)*

| Qty | Item | Link / Spec | Est. Cost | Notes |
|---|---|---|---|---|
| 1 | **ESP32-C3 SuperMini** | [amazon.com/dp/B0FB39SRR6](https://www.amazon.com/dp/B0FB39SRR6) | ~$6–$12 | USB serial light controller (`GPIO8` data, `115200` baud) |
| 1 | **SN74AHCT125N level shifter** | [amazon.com/dp/B0HFCFVQRD](https://www.amazon.com/dp/B0HFCFVQRD) | ~$5–$10 | DIP-14 3.3 V → 5 V logic buffer *(strongly recommended for flicker-free WS2812B)* |
| 1 | **109-LED WS2812B 7-ring matrix** | e.g., **Treedix** 7-ring concentric matrix (`132 × 132 mm`, 5 V, 4× M3 ears on `102 mm` sq) | ~$15–$25 | Set **109 LEDs · 115200 baud** in Session Lights |
| 1 | **Breadboard & jumper wires** | [amazon.com/dp/B09YXQJMTG](https://www.amazon.com/dp/B09YXQJMTG) | ~$6–$10 | SYB-170 mini breadboard + multicolored jumpers (no printed mount in v4 STL) |
| 1 | **330 Ω resistor** *(pack)* | [amazon.com/dp/B0HMVPV892](https://www.amazon.com/dp/B0HMVPV892) | ~$5–$8 | 1/4 W axial placed in series right at the first LED `DIN` pad |
| 1 | **0.1 µF ceramic cap (`104`)** | Bypass capacitor | ~$3–$6 | Across `SN74AHCT125N` pin 14 (`+5 V`) and pin 7 (`GND`) |
| 1 | **1000 µF electrolytic cap** *(recommended)* | 6.3 V or 10 V | ~$3–$6 | Across LED matrix `5 V` / `GND` for inrush smoothing |
| | **Lighting Subtotal** | | **~$43–$77** | *(includes spare chips/resistors/caps)* |

## Cables & Connectors

| Qty | Item | Link / Spec | Est. Cost | Notes |
|---|---|---|---|---|
| 1–2 | **Right-angle 3.5 mm audio cable** | [amazon.com/dp/B08PBTJ71T](https://www.amazon.com/dp/B08PBTJ71T) | ~$6–$10 | Low-profile plugs (straight 20 mm plugs leave only `4.76 mm` clearance behind Volbox) |
| 1 | **Short USB-A to USB-C *data* cable** | Pi USB-A → ESP32-C3 USB-C | ~$5–$8 | **Must be a data cable**, not charge-only *(skip if audio-only)* |
| 1 | **USB power cable for the Pi** | Micro-USB (Pi 3B) or USB-C (Pi 4/5) | ~$4–$7 | Matching your USB charger |
| 2 | **Lever-nut splices (e.g., Wago 221-413)** | Dedicated 5 V / GND LED feed | ~$4–$8 | Don't route full 109-LED supply current through the breadboard or ESP32 |
| | **Cables Subtotal** | | **~$19–$33** | |

## Enclosure Hardware & 3D Printing Filament

| Qty | Item | Spec | Est. Cost | Notes |
|---|---|---|---|---|
| 20 | **M3 heat-set threaded inserts** *(pack)* | `4.35 mm` CAD bore | ~$7–$10 | 6 closure, 8 driver, 2 Volbox, 4 LED clips (verify bore fit first) |
| 1 set | **M3 screws, washers & clips** | 6 closure, 8 driver, **2× M3×6 + 12 mm OD×1 mm washers** (Volbox), 4× M3 + insulating clips (LEDs) | ~$6–$10 | Kit/assortment yields spares |
| 2–4 | **Zip ties + removable adhesive dots** | Power-bay straps + diffuser rim | ~$3–$6 | Keep adhesive away from stencil cutouts |
| 1 spool | **Black PETG** | Base & cover (`218 × 218 × 76 mm`) | ~$15–$22 spool *(~$6–$10 used)* | Print `SoundMask-Base.stl` wall-face down, `SoundMask-Cover.stl` logo-face down (do **not** mirror) |
| 1 spool | **Translucent White PETG** | Diffuser (`129.2 × 1.6 mm` disk) | ~$18–$24 spool *(~$1 used)* | Or cut an equivalent translucent acrylic/polycarbonate disk |
| | **Hardware & Filament Subtotal** | | **~$49–$72** *(~$23–$37 used)* | |

## Optional Upgrades

- **USB audio adapter / DAC** (~$8–$12, e.g., *UGREEN* or *Sabrent USB to 3.5 mm*) — removes hiss from the Pi 3B's built-in 3.5 mm jack, and **required** on Pi 5 / Pi Zero 2 W.
- **14-pin DIP socket** (~$2–$5) — if soldering the `SN74AHCT125N` onto perfboard instead of the breadboard.
- **Closed-cell foam / gasket tape** (~$5–$8) — seal driver flanges and well rims cleanly against the cover.
