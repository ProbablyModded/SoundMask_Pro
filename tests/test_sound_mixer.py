from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from app.models import ResolvedSoundMixLayer, SoundRecord
from app.sound_mixer import SoundMixManager


def _sound_record(sound_id: int, path: Path, name: str) -> SoundRecord:
    return SoundRecord(
        id=sound_id,
        filename=path.name,
        display_name=name,
        category=None,
        path=path,
        mime_type="audio/mpeg",
        created_at="2026-07-01T00:00:00+00:00",
        is_active=False,
    )


def test_single_full_volume_layer_falls_back_to_original_file_without_ffmpeg(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with TemporaryDirectory() as temp_dir:
        sound_path = Path(temp_dir) / "Rain.mp3"
        sound_path.write_bytes(b"demo")
        manager = SoundMixManager(Path(temp_dir) / "mixes")
        layers = [
            ResolvedSoundMixLayer(
                sound=_sound_record(1, sound_path, "Rain"),
                volume_percent=100,
            )
        ]

        monkeypatch.setattr("app.sound_mixer.shutil.which", lambda name: None)

        assert manager.playback_source(layers) == sound_path


def test_layered_mix_requires_ffmpeg_when_rendering_needed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with TemporaryDirectory() as temp_dir:
        first_path = Path(temp_dir) / "Rain.mp3"
        second_path = Path(temp_dir) / "Birds.mp3"
        first_path.write_bytes(b"demo")
        second_path.write_bytes(b"demo")
        manager = SoundMixManager(Path(temp_dir) / "mixes")
        layers = [
            ResolvedSoundMixLayer(
                sound=_sound_record(1, first_path, "Rain"),
                volume_percent=100,
            ),
            ResolvedSoundMixLayer(
                sound=_sound_record(2, second_path, "Birds"),
                volume_percent=55,
            ),
        ]

        monkeypatch.setattr("app.sound_mixer.shutil.which", lambda name: None)

        with pytest.raises(RuntimeError, match="Install ffmpeg"):
            manager.playback_source(layers)


def test_playback_source_renders_normalized_file_when_ffmpeg_is_available(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with TemporaryDirectory() as temp_dir:
        sound_path = Path(temp_dir) / "Rain.mp3"
        sound_path.write_bytes(b"demo")
        manager = SoundMixManager(Path(temp_dir) / "mixes")
        layers = [
            ResolvedSoundMixLayer(
                sound=_sound_record(1, sound_path, "Rain"),
                volume_percent=100,
            )
        ]
        captured: dict[str, object] = {}

        monkeypatch.setattr("app.sound_mixer.shutil.which", lambda name: "/usr/bin/ffmpeg")

        def fake_run(command, check):
            captured["command"] = command
            Path(command[-1]).write_bytes(b"rendered")

        monkeypatch.setattr("app.sound_mixer.subprocess.run", fake_run)

        output_path = manager.playback_source(layers)

        assert output_path is not None
        assert output_path.suffix == ".flac"
        assert output_path != sound_path
        assert "loudnorm=I=-18.0" in str(captured["command"])
        assert "highpass=f=100" in str(captured["command"])
        assert "bass=g=1.500:f=140:w=0.707" in str(captured["command"])
        assert "treble=g=-1.000:f=7000:w=0.707" in str(captured["command"])
        assert "alimiter=limit=0.7943" in str(captured["command"])


def test_preview_source_renders_short_browser_mix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with TemporaryDirectory() as temp_dir:
        rain_path = Path(temp_dir) / "Rain.mp3"
        birds_path = Path(temp_dir) / "Birds.mp3"
        rain_path.write_bytes(b"demo")
        birds_path.write_bytes(b"demo")
        manager = SoundMixManager(Path(temp_dir) / "mixes")
        layers = [
            ResolvedSoundMixLayer(
                sound=_sound_record(1, rain_path, "Rain"),
                volume_percent=100,
            ),
            ResolvedSoundMixLayer(
                sound=_sound_record(2, birds_path, "Birds"),
                volume_percent=45,
            ),
        ]
        captured: dict[str, object] = {}

        monkeypatch.setattr("app.sound_mixer.shutil.which", lambda name: "/usr/bin/ffmpeg")

        def fake_run(command, check):
            captured["command"] = command
            Path(command[-1]).write_bytes(b"preview")

        monkeypatch.setattr("app.sound_mixer.subprocess.run", fake_run)

        output_path = manager.preview_source(layers)

        assert output_path is not None
        assert output_path.suffix == ".wav"
        assert "-t" in captured["command"]
        assert "30" in captured["command"]


def test_playback_source_applies_selected_speech_privacy_profile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with TemporaryDirectory() as temp_dir:
        sound_path = Path(temp_dir) / "Brown Noise.mp3"
        sound_path.write_bytes(b"demo")
        manager = SoundMixManager(Path(temp_dir) / "mixes")
        layers = [
            ResolvedSoundMixLayer(
                sound=_sound_record(1, sound_path, "Brown Noise"),
                volume_percent=100,
            )
        ]
        captured: dict[str, object] = {}

        monkeypatch.setattr("app.sound_mixer.shutil.which", lambda name: "/usr/bin/ffmpeg")

        def fake_run(command, check):
            captured["command"] = command
            Path(command[-1]).write_bytes(b"rendered")

        monkeypatch.setattr("app.sound_mixer.subprocess.run", fake_run)

        output_path = manager.playback_source(
            layers,
            settings={
                "sound_profile_id": "speech_privacy",
                "speaker_profile_id": "reccazr_desktop",
            },
        )

        assert output_path is not None
        command = str(captured["command"])
        assert "highpass=f=100" in command
        assert "equalizer=f=500:t=q:w=1.000:g=2.000" in command
        assert "equalizer=f=1000:t=q:w=1.000:g=2.000" in command
        assert "equalizer=f=2500:t=q:w=1.000:g=1.000" in command
        assert "equalizer=f=3000:t=q:w=1.100:g=-2.000" in command
        assert "treble=g=-2.000:f=8000:w=0.707" in command
        assert "alimiter=limit=0.8414" in command


def test_playback_source_prunes_stale_cached_mixes() -> None:
    with TemporaryDirectory() as temp_dir:
        mix_dir = Path(temp_dir) / "mixes"
        manager = SoundMixManager(mix_dir)
        keep_file = mix_dir / "mix-keep.flac"
        keep_file.write_bytes(b"keep")
        for idx in range(26):
            stale = mix_dir / f"mix-old-{idx:02d}.flac"
            stale.write_bytes(b"old")
            stale_ts = 1_700_000_000 + idx
            import os
            os.utime(stale, (stale_ts, stale_ts))

        manager._prune_old_mixes(keep=keep_file, max_files=24)

        remaining = list(mix_dir.glob("mix-*.flac"))
        assert keep_file.exists()
        assert len(remaining) <= 24
