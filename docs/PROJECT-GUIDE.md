# SoundMask project guide

SoundMask is a local-first sound-masking controller for counseling offices. It
uses calendar availability or matching events to start and stop local audio,
with optional USB-connected ESP32 lighting. The web interface is intended for
an operator on a trusted local network, not the public internet.

## Get started

Requirements: Python 3.11 or newer, Git, and `mpv` for audio. Install FFmpeg
if needed for audio processing. On macOS:

```bash
brew install python mpv ffmpeg
git clone https://github.com/nickhighland/SoundMask.git
cd SoundMask
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
soundmask serve --host 127.0.0.1 --port 8080
```

For a fork, substitute your fork's clone URL. Open
http://127.0.0.1:8080 and create an admin password. Stop the server with
Control+C. Add `--reload` for development. Run `pytest` to check the test suite.
Use a separate `SOUNDMASK_DATA_DIR` for experiments so you do not change an
existing installation's settings.

## First test

1. Open Sounds, select or upload a local audio file, and test playback. Check
   the system output device and `mpv` if you cannot hear it.
2. In Settings choose fake trigger mode. On the Dashboard add a fake block
   starting in one minute. Check that sound starts and stops around the block.
3. Set up Calendar when ready. Use a local .ics file or feed, or connect Google
   Calendar via OAuth. Select calendars and check the synced appointment view.
4. Optionally flash the ESP32-C3, connect it by USB data cable, enable Lights
   and preview each scene. See the hardware guide before wiring LEDs.

## Interface and behavior

- Dashboard: shows current playback, today's schedule and health; provides
  manual playback controls and fake blocks for testing.
- Calendar: configures Google or ICS sources, selected calendars, visible hours
  and title rules. The calendar view shows synced appointment windows.
- Sounds: manages included and uploaded audio, layered mixes and saved scenes.
- Settings: controls scheduling, active hours, buffers, audio and speaker/DSP
  profiles. Linux installations can change the web access port here.
- Lights: configures the serial controller, colors and effects, previews
  scenes and can flash the included firmware when Arduino tools are installed.
- Logs: shows local diagnostics. Updates checks and installs Linux appliance
  updates; installation may restart the service.

FreeBusy is the privacy-friendly default. Title matching supports exact,
contains, starts-with, ends-with and regex rules. Scheduling applies start
and end buffers and a maximum event duration. Manual controls can override
automatic playback. Do not put client names or sensitive information in titles.

## Calendar and privacy

For Google, enable the Calendar API and configure an OAuth client as described
in the [README](../README.md#google-calendar-setup). For ICS, enter a local
file or supported feed URL in Calendar. Treat private feed URLs and OAuth
tokens as credentials. All-day events can be ignored in Settings.

There is no microphone recording, transcription, analytics or cloud database.
Google and remote ICS sources do contact their respective services. The
trigger cache stores limited identifiers, hashes and timestamps; title matching
requires reading summaries. Keep local data, secrets and uploaded sounds out
of Git. Back up the device's data directory securely before upgrades.

## Linux appliance

On Debian/Ubuntu, clone your intended repository and run
`sudo bash scripts/install-linux.sh` from the checkout. Review the script
first: it installs system dependencies, files and systemd services and changes
system configuration. See the README for service, port, audio and update
troubleshooting. Restrict access to a trusted LAN; do not expose the app
directly to the internet. Review the update remote before deploying a fork.

## Hardware

The [v4 enclosure](../hardware/enclosure/README.md) includes base, cover and
diffuser STLs, editable CadQuery source, a STEP assembly, component renders,
fit checks and color-coded wiring sheets. It is a prototype: check real parts,
clearances, ventilation and electrical safety before assembly. The momentary
button requests OS shutdown/wake; it does not disconnect power. Audio and
power distribution are outside the wiring guide.

## Development and forks

`app/` contains FastAPI routes, templates, static assets, scheduler, calendar,
audio, lighting and SQLite code. `firmware/` contains the ESP32 sketch;
`hardware/` contains mechanical designs; `tests/` contains pytest tests.
`scripts/` and `systemd/` implement Linux installation and services.
Run `pytest` from the project root. Test with fake mode before using real
calendar data. Keep credentials and generated databases out of commits.

Fork on GitHub, clone your fork, and create a branch for changes. Set up the
environment above, run tests, then push the branch to your fork and open a
pull request. The project currently declares a proprietary license in
`pyproject.toml`; GitHub visibility alone does not grant reuse rights. Confirm
licensing and bundled audio rights with the owner before redistribution.
