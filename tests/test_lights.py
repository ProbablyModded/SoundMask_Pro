from __future__ import annotations

from app.lights import build_light_scene_payload, normalize_light_settings, resolve_runtime_light_scene


def test_build_light_scene_payload_uses_scene_specific_settings() -> None:
    settings = normalize_light_settings(
        {
            "lights_enabled": True,
            "lights_led_count": 42,
            "lights_brightness_percent": 77,
            "lights_transition_ms": 1200,
            "lights_session_color": "#112233",
            "lights_session_effect": "pulse",
        }
    )

    payload = build_light_scene_payload(settings, "session")

    assert payload == {
        "command": "scene",
        "scene": "session",
        "power": True,
        "effect": "pulse",
        "color": "#112233",
        "brightness": 77,
        "led_count": 42,
        "transition_ms": 1200,
    }


def test_build_light_scene_payload_turns_off_when_requested() -> None:
    payload = build_light_scene_payload(normalize_light_settings({}), "off")

    assert payload["power"] is False
    assert payload["effect"] == "off"
    assert payload["color"] == "#000000"


def test_resolve_runtime_light_scene_prefers_error_then_muted_then_manual() -> None:
    assert resolve_runtime_light_scene(
        lights_enabled=True,
        audio_error=True,
        muted=True,
        manual_active=True,
        session_active=True,
    ) == "error"
    assert resolve_runtime_light_scene(
        lights_enabled=True,
        audio_error=False,
        muted=True,
        manual_active=True,
        session_active=True,
    ) == "muted"
    assert resolve_runtime_light_scene(
        lights_enabled=True,
        audio_error=False,
        muted=False,
        manual_active=True,
        session_active=True,
    ) == "manual"
    assert resolve_runtime_light_scene(
        lights_enabled=True,
        audio_error=False,
        muted=False,
        manual_active=False,
        session_active=True,
    ) == "session"
    assert resolve_runtime_light_scene(
        lights_enabled=True,
        audio_error=False,
        muted=False,
        manual_active=False,
        session_active=False,
    ) == "idle"
    assert resolve_runtime_light_scene(
        lights_enabled=False,
        audio_error=False,
        muted=False,
        manual_active=False,
        session_active=True,
    ) == "off"
