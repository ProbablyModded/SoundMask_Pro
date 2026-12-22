# Third-Party Licenses & Audio Attributions

## Software License

All **SoundMask Pro** source code, web UI templates, static assets, ESP32-C3 firmware, installers, systemd units, CAD/enclosure sources, and documentation are released under the **MIT License** (see [`LICENSE`](LICENSE)).

Procedural audio files generated at runtime by `app/noise_generator.py` (white, pink, brown, and speech-shaped masking noise, calibration tone, and soft end-of-session chime) are synthesized mathematically from scratch and released under the same **MIT License**.

## Bundled Audio Samples (`app/bundled_sounds/`)

Because Creative Commons recommends **not** applying CC licenses to software, the bundled third-party sample recordings in `app/bundled_sounds/` remain under their original **Creative Commons** licenses (CC BY 4.0 / CC0 as originally sourced), which is fully compatible with distributing the application code under MIT when attribution is preserved.

| File | Embedded Metadata / Attribution | Status |
|---|---|---|
| `Birds.mp3` | No embedded artist tag | Bundled Creative Commons sample — verify exact source/CC0 vs CC BY URL if redistributing independently |
| `Brown Noise.mp3` | Generated audio (`Adobe Audition CC 2015.1`) | Bundled Creative Commons / noise sample |
| `Busy Highway.mp3` | No embedded artist tag | Bundled Creative Commons sample — verify source URL |
| `Campfire.mp3` | No embedded artist tag | Bundled Creative Commons sample — verify source URL |
| `City Square.mp3` | No embedded artist tag | Bundled Creative Commons sample — verify source URL |
| `Crowded Cafeteria.mp3` | No embedded artist tag | Bundled Creative Commons sample — verify source URL |
| `Nature - Insects.mp3` | No embedded artist tag | Bundled Creative Commons sample — verify source URL |
| `Night in the Serengeti.mp3` | Edited `Adobe Audition 25.3` | Bundled Creative Commons sample — verify source URL |
| `Pink Noise.mp3` | Generated audio (`Adobe Audition CC 2015.1`) | Bundled Creative Commons / noise sample |
| `Rain.mp3` | No embedded artist tag | Bundled Creative Commons sample — verify source URL |
| `Restaurant Ambience.mp3` | No embedded artist tag | Bundled Creative Commons sample — verify source URL |
| `Small Stream.mp3` | No embedded artist tag | Bundled Creative Commons sample — verify source URL |
| `Small Waterfall in Creek.mp3` | **Brent Simpson** — *"Running water down rocks"* | Bundled Creative Commons sample (attribution preserved) |
| `Swift River.mp3` | No embedded artist tag | Bundled Creative Commons sample — verify source URL |
| `Thunderstorm 2.mp3` | No embedded artist tag | Bundled Creative Commons sample — verify source URL |
| `Thunderstorm.mp3` | No embedded artist tag | Bundled Creative Commons sample — verify source URL |
| `Time Square NYC.mp3` | No embedded artist tag | Bundled Creative Commons sample — verify source URL |
| `Train Passing.mp3` | No embedded artist tag | Bundled Creative Commons sample — verify source URL |
| `Typing at a Keyboard.mp3` | **M4taiori** — *"Keyboard: Typing sound"* (`comment: Creative Commons`) | Bundled Creative Commons sample (attribution preserved) |
| `Waves Against Rocks.mp3` | No embedded artist tag | Bundled Creative Commons sample — verify source URL |
| `Waves.mp3` | No embedded artist tag | Bundled Creative Commons sample — verify source URL |
| `White Noise.mp3` | No embedded artist tag | Bundled Creative Commons sample — verify source URL |
| `Wind Farm.mp3` | No embedded artist tag | Bundled Creative Commons sample — verify source URL |
| `Wind.mp3` | **©klankbeeld 2013** — *"4-7 bft wind around apartment in city"* | Creative Commons Attribution (CC BY) — attribution preserved |

### Attribution Requirements for Forks & Downstream Releases

- Keep this `THIRD-PARTY-LICENSES.md` file intact whenever redistributing the bundled `app/bundled_sounds/` directory.
- Do not imply endorsement by original recording authors.
- If you add new recordings, append their author, title, source URL, and exact Creative Commons license (`CC0 1.0`, `CC BY 4.0`, etc.) to the table above.
