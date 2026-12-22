from __future__ import annotations

import math
import random
import struct
import wave
from pathlib import Path

NOISE_TYPES: list[tuple[str, str, str]] = [
    ("speech_shaped", "Speech-Shaped", "Weighted toward 250 Hz–4 kHz human speech bands for privacy."),
    ("pink", "Pink Noise", "Balanced -3 dB/octave spectrum for natural acoustic warmth."),
    ("brown", "Brown Noise", "Deep -6 dB/octave low-end rumble resembling gentle rain or HVAC."),
    ("white", "White Noise", "Flat equal-energy spectrum across audible frequencies."),
]

VALID_NOISE_TYPES = {item[0] for item in NOISE_TYPES}


def normalize_noise_type(raw: str | None) -> str:
    candidate = str(raw or "speech_shaped").strip().lower()
    return candidate if candidate in VALID_NOISE_TYPES else "speech_shaped"


def ffmpeg_noise_filter(noise_type: str) -> str:
    """Returns an ffmpeg/mpv lavfi filter expression for real-time non-repeating masking noise."""
    kind = normalize_noise_type(noise_type)
    if kind == "white":
        return "anoisesrc=color=white:amplitude=0.35:sample_rate=44100,lowpass=f=12000"
    if kind == "brown":
        return "anoisesrc=color=brown:amplitude=0.45:sample_rate=44100,highpass=f=60,lowpass=f=4500"
    if kind == "pink":
        return "anoisesrc=color=pink:amplitude=0.4:sample_rate=44100,highpass=f=70,lowpass=f=9000"
    # Speech-shaped masking: pink base boosted gently across speech intelligibility bands.
    return (
        "anoisesrc=color=pink:amplitude=0.38:sample_rate=44100,"
        "highpass=f=120,lowpass=f=5500,"
        "equalizer=f=500:t=q:w=1.0:g=2.5,"
        "equalizer=f=1250:t=q:w=0.9:g=3.0,"
        "equalizer=f=2500:t=q:w=1.1:g=1.5,"
        "alimiter=limit=0.85"
    )


def _write_mono_wav(path: Path, samples: list[float], sample_rate: int = 22050) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    peak = max((abs(s) for s in samples), default=1.0) or 1.0
    scale = 0.72 / peak if peak > 0.72 else 1.0
    pcm = bytearray()
    for sample in samples:
        clamped = max(-1.0, min(1.0, sample * scale))
        pcm.extend(struct.pack("<h", int(clamped * 32767)))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(bytes(pcm))
    return path


def _synthesize_noise_samples(
    noise_type: str,
    *,
    duration_seconds: float,
    sample_rate: int = 22050,
    seed: int = 42,
) -> list[float]:
    kind = normalize_noise_type(noise_type)
    rng = random.Random(seed)
    count = max(1, int(sample_rate * duration_seconds))
    out: list[float] = [0.0] * count

    if kind == "white":
        for i in range(count):
            out[i] = rng.uniform(-0.5, 0.5)
    elif kind == "brown":
        last = 0.0
        for i in range(count):
            white = rng.uniform(-1.0, 1.0)
            last = (last + 0.02 * white) / 1.02
            out[i] = last * 3.0
    else:
        # Paul Kellet pink noise approximation (smooth, studio-grade).
        b0 = b1 = b2 = b3 = b4 = b5 = b6 = 0.0
        hp_prev = 0.0
        hp_x = 0.0
        lp_prev = 0.0
        for i in range(count):
            w = rng.uniform(-1.0, 1.0)
            b0 = 0.99886 * b0 + w * 0.0555179
            b1 = 0.99332 * b1 + w * 0.0750759
            b2 = 0.96900 * b2 + w * 0.1538520
            b3 = 0.86650 * b3 + w * 0.3104856
            b4 = 0.55000 * b4 + w * 0.5329522
            b5 = -0.7616 * b5 - w * 0.0168980
            sample = (b0 + b1 + b2 + b3 + b4 + b5 + b6 + w * 0.5362) * 0.09
            b6 = w * 0.115926
            if kind == "speech_shaped":
                # Gentle bandpass ~180 Hz - 4.2 kHz to emphasize vocal masking range.
                hp = 0.95 * (hp_prev + sample - hp_x)
                hp_x = sample
                hp_prev = hp
                lp_prev = lp_prev + 0.42 * (hp - lp_prev)
                sample = lp_prev * 1.45
            out[i] = sample

    # Apply short seamless crossfade tail so looping sounds click-free.
    fade_len = min(int(sample_rate * 0.08), count // 4)
    for i in range(fade_len):
        t = i / max(1, fade_len)
        out[i] *= t
        out[count - 1 - i] *= t
    return out


def generate_noise_wav(
    path: Path,
    noise_type: str = "speech_shaped",
    *,
    duration_seconds: float = 12.0,
    sample_rate: int = 22050,
    seed: int = 42,
) -> Path:
    samples = _synthesize_noise_samples(
        noise_type,
        duration_seconds=duration_seconds,
        sample_rate=sample_rate,
        seed=seed,
    )
    return _write_mono_wav(path, samples, sample_rate=sample_rate)


def generate_calibration_wav(
    path: Path,
    *,
    duration_seconds: float = 15.0,
    sample_rate: int = 22050,
) -> Path:
    return generate_noise_wav(
        path,
        "pink",
        duration_seconds=duration_seconds,
        sample_rate=sample_rate,
        seed=1337,
    )


def generate_soft_chime_wav(
    path: Path,
    *,
    duration_seconds: float = 2.4,
    sample_rate: int = 22050,
) -> Path:
    """Generates a gentle warm two-note harmonic cue suitable for therapy offices."""
    count = int(sample_rate * duration_seconds)
    samples: list[float] = []
    # Soft warm fifth: D4 (293.66 Hz) -> A4 (440 Hz)
    for i in range(count):
        t = i / sample_rate
        val = 0.0
        if t >= 0.0:
            env1 = min(1.0, t / 0.04) * math.exp(-t * 2.1)
            val += env1 * (0.28 * math.sin(2 * math.pi * 293.66 * t) + 0.08 * math.sin(2 * math.pi * 587.33 * t))
        if t >= 0.42:
            t2 = t - 0.42
            env2 = min(1.0, t2 / 0.05) * math.exp(-t2 * 1.8)
            val += env2 * (0.26 * math.sin(2 * math.pi * 440.0 * t2) + 0.06 * math.sin(2 * math.pi * 880.0 * t2))
        samples.append(val)
    return _write_mono_wav(path, samples, sample_rate=sample_rate)


def evaluate_calibration_dba(measured_dba: float, target_dba: float = 48.0) -> dict[str, str]:
    diff = measured_dba - target_dba
    if abs(diff) <= 2.5:
        return {
            "state": "ok",
            "verdict": "Optimal speech privacy",
            "guidance": f"Within ±2.5 dBA of your {target_dba:.0f} dBA target. Keep this volume knob position marked.",
        }
    if diff < -2.5:
        return {
            "state": "warning",
            "verdict": "Slightly quiet",
            "guidance": f"About {abs(diff):.1f} dBA below target. Raise master volume by ~{min(40, round(abs(diff) * 4))}% or switch to Speech Privacy DSP.",
        }
    return {
        "state": "warning",
        "verdict": "Louder than target",
        "guidance": f"About {diff:.1f} dBA above target. Lower master volume by ~{min(40, round(diff * 4))}% for less listener fatigue.",
    }
