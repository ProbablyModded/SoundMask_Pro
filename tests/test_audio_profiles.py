from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from app.audio_profiles import AudioProfileStore


def test_audio_profile_store_loads_bundled_profiles() -> None:
    store = AudioProfileStore()

    sound_profiles = {profile.id for profile in store.list_sound_profiles()}
    speaker_profiles = {profile.id for profile in store.list_speaker_profiles()}

    assert {
        "natural",
        "warm_brown",
        "speech_privacy",
        "small_speaker_safe",
        "night_gentle",
    }.issubset(sound_profiles)
    assert {
        "generic_small_speakers",
        "reccazr_desktop",
        "dayton_3inch",
    }.issubset(speaker_profiles)


def test_audio_profile_store_clamps_highpass_for_small_speakers() -> None:
    store = AudioProfileStore()

    effective = store.resolve(
        {
            "sound_profile_id": "warm_brown",
            "speaker_profile_id": "generic_small_speakers",
        }
    )

    assert effective.highpass_hz == 100
    assert effective.limiter_ceiling_db == -2.0
    assert any("clamped" in warning.lower() for warning in effective.warnings)


def test_audio_profile_store_allows_unsafe_highpass_override() -> None:
    store = AudioProfileStore()

    effective = store.resolve(
        {
            "sound_profile_id": "natural",
            "speaker_profile_id": "generic_small_speakers",
            "advanced_audio_settings_enabled": True,
            "advanced_audio_allow_unsafe_highpass": True,
            "advanced_audio_highpass_hz": 60,
        }
    )

    assert effective.highpass_hz == 60
    assert not any("clamped" in warning.lower() for warning in effective.warnings)


def test_audio_profile_store_falls_back_to_natural_when_profile_json_is_invalid() -> None:
    with TemporaryDirectory() as temp_dir:
        custom_root = Path(temp_dir)
        (custom_root / "dsp").mkdir(parents=True, exist_ok=True)
        (custom_root / "speakers").mkdir(parents=True, exist_ok=True)
        (custom_root / "dsp" / "broken_profile.json").write_text(
            "{not-valid-json",
            encoding="utf-8",
        )
        store = AudioProfileStore(custom_root=custom_root)

        effective = store.resolve(
            {
                "sound_profile_id": "broken_profile",
                "speaker_profile_id": "generic_small_speakers",
            }
        )

        assert effective.sound_profile_id == "natural"
        assert effective.sound_profile_name == "Natural"
        assert effective.used_fallback_profile is True
