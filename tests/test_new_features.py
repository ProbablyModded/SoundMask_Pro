from __future__ import annotations

import wave
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from app.config import AppConfig, AppPaths
from app.db import SENSITIVE_SETTING_KEYS, init_db
from app.integrations import (
    build_ha_discovery_payloads,
    build_mqtt_connect_packet,
    build_mqtt_publish_packet,
    sign_webhook_payload,
)
from app.models import SoundMixLayer, SoundPreset, TriggerBlock
from app.noise_generator import (
    evaluate_calibration_dba,
    ffmpeg_noise_filter,
    generate_calibration_wav,
    generate_noise_wav,
    generate_soft_chime_wav,
)
from app.scene_automation import (
    compute_adaptive_playback,
    resolve_active_scene_override,
    time_in_window,
)


def _make_db(temp_dir: str):
    paths = AppPaths(
        root=temp_dir,
        database=f"{temp_dir}/SoundMask.sqlite",
        sounds=f"{temp_dir}/sounds",
        tokens=f"{temp_dir}/tokens",
        logs=f"{temp_dir}/logs",
    )
    config = AppConfig(
        env="test",
        host="127.0.0.1",
        port=8080,
        session_secret="test-secret",
        google_client_secret=None,
        paths=paths,
    )
    for folder in (paths.root, paths.sounds, paths.tokens, paths.logs):
        Path(folder).mkdir(parents=True, exist_ok=True)
    return init_db(config), paths


def test_daypart_and_rule_scene_override_priority() -> None:
    assert time_in_window(time(23, 0), time(22, 0), time(6, 0)) is True
    assert time_in_window(time(5, 30), time(22, 0), time(6, 0)) is True
    assert time_in_window(time(12, 0), time(22, 0), time(6, 0)) is False

    now = datetime(2026, 7, 1, 14, 0, tzinfo=timezone.utc)
    dayparts = [
        {
            "id": "dp-1",
            "name": "Afternoon Focus",
            "start_time": "09:00",
            "end_time": "17:00",
            "preset_id": "preset-1",
            "led_color": "#38BDF8",
            "led_effect": "solid",
            "volume_override": 65,
        }
    ]
    presets = {
        "preset-1": SoundPreset("preset-1", "Rain", [], "", ""),
        "preset-2": SoundPreset("preset-2", "Deep Privacy", [], "", ""),
    }
    settings = {"schedule_scenes_enabled": True, "timezone_name": "UTC"}

    daypart_match = resolve_active_scene_override(now, settings, dayparts, {}, None, presets)
    assert daypart_match is not None
    assert daypart_match.source == "daypart"
    assert daypart_match.name == "Afternoon Focus"
    assert daypart_match.volume_override == 65

    active_block = TriggerBlock(
        start_time=now - timedelta(minutes=10),
        end_time=now + timedelta(minutes=50),
        matched_rule_id=7,
    )
    rule_bindings = {"7": {"preset_id": "preset-2", "led_color": "#10B981", "led_effect": "pulse"}}
    rule_match = resolve_active_scene_override(now, settings, dayparts, rule_bindings, active_block, presets)
    assert rule_match is not None
    assert rule_match.source == "rule"
    assert rule_match.preset_id == "preset-2"
    assert rule_match.led_color == "#10B981"


def test_adaptive_ramp_break_floor_and_end_warning_chime() -> None:
    now = datetime(2026, 7, 1, 14, 0, tzinfo=timezone.utc)
    settings = {
        "active_hours_enabled": True,
        "active_hours_start": "07:00",
        "active_hours_end": "21:00",
        "timezone_name": "UTC",
        "adaptive_ramp_enabled": True,
        "adaptive_ramp_minutes": 4,
        "break_ambience_enabled": True,
        "break_volume_percent": 20,
        "end_warning_enabled": True,
        "end_warning_minutes": 5,
        "end_warning_chime_enabled": True,
        "end_warning_led_color": "#F59E0B",
    }

    # Break ambience kicks in during idle active hours
    break_plan = compute_adaptive_playback(
        now, settings, base_should_play=False, base_reason="idle", active_block=None, base_volume_percent=70
    )
    assert break_plan.should_play is True
    assert break_plan.reason == "break_ambience"
    assert break_plan.effective_volume_percent == 20

    # Ramp at halfway through 4-min window -> ~65% of 80 = 52
    block = TriggerBlock(start_time=now - timedelta(minutes=2), end_time=now + timedelta(minutes=58))
    ramp_plan = compute_adaptive_playback(
        now, settings, base_should_play=True, base_reason="calendar_active", active_block=block, base_volume_percent=80
    )
    assert 48 <= ramp_plan.effective_volume_percent <= 56
    assert ramp_plan.ending_soon is False

    # End-of-session warning fires chime once per block end_time
    ending_block = TriggerBlock(start_time=now - timedelta(minutes=56), end_time=now + timedelta(minutes=4))
    warn_plan = compute_adaptive_playback(
        now,
        settings,
        base_should_play=True,
        base_reason="calendar_active",
        active_block=ending_block,
        base_volume_percent=70,
    )
    assert warn_plan.ending_soon is True
    assert warn_plan.should_trigger_chime is True
    assert warn_plan.led_color_override == "#F59E0B"
    assert warn_plan.led_effect_override == "pulse"

    repeat_plan = compute_adaptive_playback(
        now,
        settings,
        base_should_play=True,
        base_reason="calendar_active",
        active_block=ending_block,
        base_volume_percent=70,
        last_chime_key=warn_plan.end_warning_key,
    )
    assert repeat_plan.ending_soon is True
    assert repeat_plan.should_trigger_chime is False


@pytest.mark.parametrize("noise_type", ["white", "pink", "brown", "speech_shaped"])
def test_noise_generator_and_chime_produce_valid_wav_assets(noise_type: str) -> None:
    assert "anoisesrc" in ffmpeg_noise_filter(noise_type)
    with TemporaryDirectory() as td:
        wav_path = generate_noise_wav(Path(td) / f"{noise_type}.wav", noise_type, duration_seconds=0.5)
        with wave.open(str(wav_path), "rb") as handle:
            assert handle.getnchannels() == 1
            assert handle.getsampwidth() == 2
            assert handle.getnframes() > 0

        cal_path = generate_calibration_wav(Path(td) / "cal.wav", duration_seconds=0.4)
        assert cal_path.exists()
        chime_path = generate_soft_chime_wav(Path(td) / "chime.wav", duration_seconds=0.5)
        assert chime_path.exists()


def test_calibration_evaluation_verdicts() -> None:
    assert evaluate_calibration_dba(48.0, 48.0)["state"] == "ok"
    assert evaluate_calibration_dba(42.0, 48.0)["verdict"] == "Slightly quiet"
    assert evaluate_calibration_dba(54.0, 48.0)["verdict"] == "Louder than target"


def test_integrations_hmac_mqtt_and_ha_discovery() -> None:
    sig = sign_webhook_payload(b'{"ok":true}', "topsecret")
    assert sig.startswith("sha256=") and len(sig) == 71

    conn = build_mqtt_connect_packet("sm-1", username="u", password="p")
    assert conn[0] == 0x10 and b"MQTT" in conn

    pub = build_mqtt_publish_packet("soundmask/state", b'{"state":"idle"}', retain=True)
    assert pub[0] == 0x31 and b"soundmask/state" in pub

    discovery = build_ha_discovery_payloads("office")
    assert "homeassistant/sensor/office_state/config" in discovery
    assert "homeassistant/binary_sensor/office_muted/config" in discovery


def test_backup_export_excludes_secrets_and_import_restores_config() -> None:
    with TemporaryDirectory() as td1, TemporaryDirectory() as td2:
        db1, p1 = _make_db(td1)
        rain_file = Path(p1.sounds) / "Rain.mp3"
        rain_file.write_bytes(b"rain")
        rain = db1.add_sound("Rain.mp3", "Rain", str(rain_file), "audio/mpeg", category="Water")
        db1.update_sound_metadata(rain.id, display_name="Soft Rain", category="Nature")
        preset = db1.save_sound_preset("Evening", [SoundMixLayer(rain.id, 75)])
        db1.toggle_favorite_preset(preset.id)
        db1.save_daypart_scene(
            name="Night Mode",
            start_time="19:00",
            end_time="23:00",
            preset_id=preset.id,
            led_color="#6366F1",
            led_effect="pulse",
            volume_override=45,
        )
        db1.set_setting("admin_password_hash", "super-secret-hash")
        db1.set_setting("api_token", "secret-token")
        db1.set_setting("webhook_secret", "wh-secret")
        db1.set_setting("mqtt_password", "mqtt-pass")
        db1.set_setting("volume_percent", 88)

        bundle = db1.export_backup_bundle()
        for sensitive in SENSITIVE_SETTING_KEYS:
            assert sensitive not in bundle["settings"]

        db2, p2 = _make_db(td2)
        rain_file2 = Path(p2.sounds) / "Rain.mp3"
        rain_file2.write_bytes(b"rain")
        db2.add_sound("Rain.mp3", "Rain", str(rain_file2), "audio/mpeg", category="Water")
        counts = db2.import_backup_bundle(bundle)
        assert counts["presets"] == 1
        assert counts["daypart_scenes"] == 1
        assert db2.get_setting("volume_percent") == 88
        assert db2.get_sound_by_filename("Rain.mp3").display_name == "Soft Rain"
        assert db2.get_favorite_preset_ids() == [preset.id]
        assert db2.get_setting("admin_password_hash") is None

        with pytest.raises(ValueError):
            db2.import_backup_bundle({"schema_version": 99})
