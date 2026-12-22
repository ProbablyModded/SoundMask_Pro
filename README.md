# SoundMask Pro

**Local-first, privacy-preserving acoustic masking appliance for counseling offices & quiet studios.**

🌐 **Documentation & Visual Site:** [probablymodded.github.io/SoundMask_Pro](https://probablymodded.github.io/SoundMask_Pro/) · **License:** [MIT](LICENSE) (code & hardware) + [Creative Commons](THIRD-PARTY-LICENSES.md) (bundled audio)

![SoundMask v4 Enclosure](hardware/enclosure/docs/SoundMask-Render.png)

SoundMask Pro watches Google Calendar or any `.ics` feed and smoothly drives local ambient masking audio (`mpv` / `ffmpeg`) plus an optional USB-connected **ESP32-C3 backlit LED logo matrix**. Zero microphones, zero recording, zero analytics, zero cloud databases.

## ⚡ One-Line Raspberry Pi Install (Ultra-Lightweight)

Runs cleanly on **Raspberry Pi OS Lite** (Pi Zero 2 W, Pi 3, Pi 4, Pi 5) with `--no-install-recommends`, direct ALSA audio (no PulseAudio/PipeWire/desktop bloat), RAM-tuned mix lengths, and a `256 MB` systemd ceiling:

```bash
curl -fsSL https://raw.githubusercontent.com/ProbablyModded/SoundMask_Pro/main/scripts/install-pi.sh | sudo bash
```

Optional flags:

- `--with-esp32` — also install `arduino-cli`, `esp32:esp32`, `Adafruit NeoPixel`, and `ArduinoJson` for in-app USB firmware flashing.
- `--port 8080` — serve on a custom port (default `80`).
- `--hostname myroom` — customize the `.local` mDNS name (default `soundmask.local`).
- `--uninstall` — stop and remove services & `/opt/SoundMask` while keeping your `/var/lib/soundmask` backup.

After install, open `http://soundmask.local` (or `http://soundmask.local/kiosk` on a wall tablet!).

## Highlights

- **Hardware-Matched Obsidian & Daylight UI** — Animated v4 backlit waveform logo, interactive SVG rotary volume dial (`Boost` zone 101–150%), live waveform meter, and responsive mobile drawer.
- **Acoustic Studio & Real-Time Web Audio Audition** — Blend bundled/uploaded channels with **Play Mix Live**, instant category/search filters, drag-and-drop multi-upload, inline rename/re-categorize, floating unsaved-mix bar, and Dashboard favorite pins.
- **Seamless Procedural Masking Noise** — Built-in Web Audio & WAV generator for `Speech-Shaped`, `Pink`, `Brown`, and `White` noise with zero loop seams.
- **Schedule-Linked Scenes & Adaptive Cues** — Daypart windows (including overnight), per-rule bindings, gentle start ramps, break ambience floor, and end-of-session amber LED pulse + optional soft chime.
- **ESP32-C3 LED Matrix Designer** — Live virtual v4 faceplate simulator, scene colors/effects, one-click `109 LEDs · 115200` preset, and in-app firmware flashing.
- **PWA Wall-Tablet Kiosk Mode** — Installable `/kiosk` view with giant backlit dial, quick Mute/Play, favorite presets, and Screen Wake Lock.
- **Acoustic Calibration Wizard** — Play a pink-noise reference tone, enter an external SPL meter dBA reading, and get speech-privacy guidance (still zero microphones).
- **Local REST API, Webhooks & Home Assistant MQTT** — Constant-time Bearer-token `/api/v1/*`, HMAC-SHA256 webhooks, and zero-dependency MQTT 3.1.1 auto-discovery.
- **Backup & Restore** — Portable JSON export/import that strictly excludes password hashes, API tokens, MQTT passwords, webhook secrets, and OAuth tokens.
- **Prompt-Driven Auto-Updates** — Checks periodically (every 12h + daily systemd timer) and displays a dismissible **Install Update / Remind Later** banner across the UI before applying updates.

## macOS / Local Development

```bash
brew install python mpv ffmpeg
git clone https://github.com/ProbablyModded/SoundMask_Pro.git
cd SoundMask_Pro
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
soundmask serve --host 127.0.0.1 --port 8080 --reload
```

Run tests: `pytest` (use `SOUNDMASK_DATA_DIR=./data/dev` to isolate experiments).

## Debian / Ubuntu Linux Server

```bash
git clone https://github.com/ProbablyModded/SoundMask_Pro.git ~/src/SoundMask_Pro
cd ~/src/SoundMask_Pro
sudo bash scripts/install-linux.sh
```

## Hardware, Wiring & Printing

See [`hardware/enclosure/README.md`](hardware/enclosure/README.md) and the full visual walkthrough on the [SoundMask Pro GitHub site](https://probablymodded.github.io/SoundMask_Pro/#hardware) for:

- STL & STEP files (`SoundMask-Base.stl`, `SoundMask-Cover.stl`, `SoundMask-Diffuser.stl`, `SoundMask.step`)
- Complete parts shopping list ([`hardware/enclosure/SHOPPING-LIST.md`](hardware/enclosure/SHOPPING-LIST.md))
- CadQuery parametric source (`enclosure.py`) & validator (`verify.py`)
- Color-coded 3-page wiring guide, schematic PDF, fit guide PDF, and lightbox diffuser assembly
- ESP32-C3 Arduino sketch (`firmware/esp32_c3_light_controller/esp32_c3_light_controller.ino`)

## Privacy

SoundMask Pro has **no microphones, no audio recording, no transcription, no analytics, and no remote cloud database**. In FreeBusy mode it only caches hashed event IDs and start/end timestamps. Restrict web access to a trusted LAN—do not expose it directly to the public internet.

## License

- **Code, UI, firmware, scripts, CAD & docs:** [MIT License](LICENSE)
- **Bundled third-party audio samples (`app/bundled_sounds/`):** Creative Commons — see [THIRD-PARTY-LICENSES.md](THIRD-PARTY-LICENSES.md) for attributions.
