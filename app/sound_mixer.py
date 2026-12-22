from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import subprocess
from pathlib import Path
from threading import RLock
from typing import Any, Mapping
from uuid import uuid4

from app.audio_profiles import (
    DEFAULT_SOUND_PROFILE_ID,
    DEFAULT_SPEAKER_PROFILE_ID,
    AudioProfileStore,
    EffectiveAudioProfile,
)
from app.models import ResolvedSoundMixLayer

MIX_RENDER_SECONDS = max(20, int(os.getenv("SOUNDMASK_MIX_SECONDS", "90")))
PREVIEW_RENDER_SECONDS = 30
NORMALIZED_TARGET_LUFS = -18.0


class SoundMixManager:
    def __init__(
        self,
        mix_dir: Path,
        audio_profile_store: AudioProfileStore | None = None,
    ):
        self.mix_dir = mix_dir
        self.mix_dir.mkdir(parents=True, exist_ok=True)
        self.audio_profile_store = audio_profile_store or AudioProfileStore()
        self._render_lock = RLock()

    def diagnostics(self) -> dict[str, object]:
        ffmpeg_path = shutil.which("ffmpeg")
        return {
            "ffmpeg_available": bool(ffmpeg_path),
            "ffmpeg_path": ffmpeg_path,
            "render_seconds": MIX_RENDER_SECONDS,
            "preview_seconds": PREVIEW_RENDER_SECONDS,
            "normalization_supported": bool(ffmpeg_path),
            "normalization_target_lufs": NORMALIZED_TARGET_LUFS,
        }

    def describe_layers(self, layers: list[ResolvedSoundMixLayer]) -> str:
        if not layers:
            return "No mix selected"
        names = [layer.sound.display_name for layer in layers]
        if len(names) == 1:
            return names[0]
        if len(names) == 2:
            return f"{names[0]} + {names[1]}"
        return f"{names[0]} + {len(names) - 1} more"

    def playback_source(
        self,
        layers: list[ResolvedSoundMixLayer],
        settings: Mapping[str, Any] | None = None,
    ) -> Path | None:
        if not layers:
            return None

        effective_profile = self.audio_profile_store.resolve(settings or {})
        ffmpeg_path = shutil.which("ffmpeg")
        if not ffmpeg_path:
            first_layer = layers[0]
            if (
                len(layers) == 1
                and first_layer.volume_percent == 100
                and not self._requires_render_without_ffmpeg(layers, effective_profile)
            ):
                return first_layer.sound.path
            raise RuntimeError(
                "Install ffmpeg to use layered mixes, sound profiles, loudness normalization, or per-layer sound levels."
            )
        return self._render_mix(
            Path(ffmpeg_path),
            layers,
            effective_profile=effective_profile,
            purpose="playback",
            output_suffix=".flac",
            duration_seconds=MIX_RENDER_SECONDS,
            codec="flac",
        )

    def preview_source(
        self,
        layers: list[ResolvedSoundMixLayer],
        settings: Mapping[str, Any] | None = None,
    ) -> Path | None:
        if not layers:
            return None

        effective_profile = self.audio_profile_store.resolve(settings or {})
        ffmpeg_path = shutil.which("ffmpeg")
        if not ffmpeg_path:
            first_layer = layers[0]
            if (
                len(layers) == 1
                and first_layer.volume_percent == 100
                and not self._requires_render_without_ffmpeg(layers, effective_profile)
            ):
                return first_layer.sound.path
            raise RuntimeError(
                "Install ffmpeg to preview layered mixes or sound profiles in the browser."
            )
        return self._render_mix(
            Path(ffmpeg_path),
            layers,
            effective_profile=effective_profile,
            purpose="preview",
            output_suffix=".wav",
            duration_seconds=PREVIEW_RENDER_SECONDS,
            codec="pcm_s16le",
        )

    def _render_mix(
        self,
        ffmpeg_path: Path,
        layers: list[ResolvedSoundMixLayer],
        *,
        effective_profile: EffectiveAudioProfile,
        purpose: str,
        output_suffix: str,
        duration_seconds: int,
        codec: str,
    ) -> Path:
        output_path = self.mix_dir / (
            f"{self._mix_fingerprint(layers, effective_profile, purpose=purpose, duration_seconds=duration_seconds)}"
            f"{output_suffix}"
        )
        with self._render_lock:
            if output_path.exists():
                return output_path

            temp_path = output_path.with_name(
                f".{output_path.stem}.{uuid4().hex[:8]}.tmp{output_suffix}"
            )
            command: list[str] = [
                str(ffmpeg_path),
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
            ]
            for layer in layers:
                command.extend(["-stream_loop", "-1", "-i", str(layer.sound.path)])

            filter_parts = [
                (
                    f"[{index}:a]loudnorm=I={NORMALIZED_TARGET_LUFS:.1f}:LRA=11:TP=-1.5,"
                    f"volume={max(0, min(layer.volume_percent, 100)) / 100:.4f}"
                    f"[a{index}]"
                )
                for index, layer in enumerate(layers)
            ]
            mixed_inputs = "".join(f"[a{index}]" for index in range(len(layers)))
            post_mix_filters = self._post_mix_filters(layers, effective_profile)
            filter_parts.append(
                (
                    f"{mixed_inputs}amix=inputs={len(layers)}:"
                    f"normalize=0:duration=longest,{','.join(post_mix_filters)}[out]"
                )
            )
            command.extend(
                [
                    "-filter_complex",
                    ";".join(filter_parts),
                    "-map",
                    "[out]",
                    "-t",
                    str(duration_seconds),
                    "-ar",
                    "44100",
                    "-ac",
                    "2",
                    "-c:a",
                    codec,
                    str(temp_path),
                ]
            )
            try:
                subprocess.run(command, check=True)
                temp_path.replace(output_path)
            except subprocess.CalledProcessError as exc:
                temp_path.unlink(missing_ok=True)
                raise RuntimeError("ffmpeg could not build the layered mix.") from exc
            except OSError as exc:
                temp_path.unlink(missing_ok=True)
                raise RuntimeError("Could not save the rendered layered mix.") from exc
            self._prune_old_mixes(keep=output_path)
            return output_path

    def _prune_old_mixes(self, *, keep: Path, max_files: int = 24) -> None:
        cached = [
            path
            for path in self.mix_dir.glob("mix-*")
            if path.is_file() and path != keep and not path.name.startswith(".")
        ]
        if len(cached) < max_files:
            return
        cached.sort(key=lambda path: path.stat().st_mtime)
        for stale in cached[: len(cached) - max_files + 1]:
            stale.unlink(missing_ok=True)

    def _mix_fingerprint(
        self,
        layers: list[ResolvedSoundMixLayer],
        effective_profile: EffectiveAudioProfile,
        *,
        purpose: str,
        duration_seconds: int,
    ) -> str:
        payload = [
            {
                "sound_id": layer.sound.id,
                "path": str(layer.sound.path),
                "volume_percent": layer.volume_percent,
                "size": layer.sound.path.stat().st_size if layer.sound.path.exists() else 0,
                "mtime_ns": (
                    layer.sound.path.stat().st_mtime_ns
                    if layer.sound.path.exists()
                    else 0
                ),
            }
            for layer in layers
        ]
        encoded = json.dumps(
            {
                "purpose": purpose,
                "duration_seconds": duration_seconds,
                "layers": payload,
                "effective_audio_profile": effective_profile.to_payload(),
                "normalization_target_lufs": NORMALIZED_TARGET_LUFS,
            },
            sort_keys=True,
        ).encode("utf-8")
        return f"mix-{hashlib.sha256(encoded).hexdigest()[:16]}"

    def _post_mix_filters(
        self,
        layers: list[ResolvedSoundMixLayer],
        effective_profile: EffectiveAudioProfile,
    ) -> list[str]:
        filters: list[str] = []

        # Keep a little headroom before DSP when multiple layers are active so the
        # final limiter is cleaning up peaks instead of constantly flattening the mix.
        if len(layers) > 1:
            filters.append(f"volume={1 / math.sqrt(len(layers)):.4f}")

        filters.append(f"highpass=f={effective_profile.highpass_hz}")
        if effective_profile.low_shelf is not None:
            filters.append(
                "bass="
                f"g={effective_profile.low_shelf.gain_db:.3f}:"
                f"f={effective_profile.low_shelf.freq_hz}:"
                "w=0.707"
            )
        if effective_profile.high_shelf is not None:
            filters.append(
                "treble="
                f"g={effective_profile.high_shelf.gain_db:.3f}:"
                f"f={effective_profile.high_shelf.freq_hz}:"
                "w=0.707"
            )
        for band in effective_profile.eq_bands:
            filters.append(
                "equalizer="
                f"f={band.freq_hz}:"
                "t=q:"
                f"w={band.q:.3f}:"
                f"g={band.gain_db:.3f}"
            )
        filters.append(
            f"alimiter=limit={self._db_to_linear(effective_profile.limiter_ceiling_db):.4f}"
        )
        return filters

    def _requires_render_without_ffmpeg(
        self,
        layers: list[ResolvedSoundMixLayer],
        effective_profile: EffectiveAudioProfile,
    ) -> bool:
        if len(layers) != 1:
            return True
        if layers[0].volume_percent != 100:
            return True
        if effective_profile.advanced_enabled:
            return True
        return (
            effective_profile.sound_profile_id != DEFAULT_SOUND_PROFILE_ID
            or effective_profile.speaker_profile_id != DEFAULT_SPEAKER_PROFILE_ID
        )

    def _db_to_linear(self, db_value: float) -> float:
        return max(0.1, min(1.0, 10 ** (db_value / 20)))
