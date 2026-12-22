from __future__ import annotations

import json

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from app.audio import MAX_MPV_VOLUME_PERCENT
from app.audio_profiles import (
    ADVANCED_EQ_PLACEHOLDER,
    AudioProfileValidationError,
    DEFAULT_SOUND_PROFILE_ID,
    DEFAULT_SPEAKER_PROFILE_ID,
    parse_eq_band_payload_json,
)
from app.auth import login_required
from app.network_config import load_status as load_network_status
from app.network_config import request_port_change
from app.timezones import timezone_context, validate_timezone_name

router = APIRouter(prefix="/settings")


def _normalized_volume_percent(raw_value: int) -> int:
    return max(0, min(int(raw_value), MAX_MPV_VOLUME_PERCENT))


def _optional_int_field(
    raw_value: str,
    *,
    label: str,
    minimum: int,
    maximum: int,
) -> str | int:
    value = raw_value.strip()
    if not value:
        return ""
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError(f"{label} must be a whole number.") from exc
    if parsed < minimum or parsed > maximum:
        raise ValueError(f"{label} must be between {minimum} and {maximum}.")
    return parsed


def _optional_float_field(
    raw_value: str,
    *,
    label: str,
    minimum: float,
    maximum: float,
) -> str | float:
    value = raw_value.strip()
    if not value:
        return ""
    try:
        parsed = float(value)
    except ValueError as exc:
        raise ValueError(f"{label} must be a number.") from exc
    if parsed < minimum or parsed > maximum:
        raise ValueError(f"{label} must be between {minimum:g} and {maximum:g}.")
    return round(parsed, 3)


VALID_TRIGGER_MODES = {"freebusy", "title_match", "fake"}
COMMON_TIMEZONES = [
    "America/New_York",
    "America/Chicago",
    "America/Denver",
    "America/Los_Angeles",
    "America/Phoenix",
    "America/Anchorage",
    "Pacific/Honolulu",
    "Europe/London",
    "Europe/Paris",
    "Europe/Berlin",
    "Asia/Tokyo",
    "Australia/Sydney",
    "UTC",
]


def _sound_profile_payload(profile) -> dict[str, object]:
    return {
        "id": profile.id,
        "name": profile.display_name,
        "description": profile.description,
        "highpass_hz": profile.highpass_hz,
        "low_shelf": profile.low_shelf.to_payload() if profile.low_shelf else None,
        "high_shelf": profile.high_shelf.to_payload() if profile.high_shelf else None,
        "eq_bands": [band.to_payload() for band in profile.eq_bands],
        "limiter_ceiling_db": profile.limiter_ceiling_db,
    }


def _speaker_profile_payload(profile) -> dict[str, object]:
    return {
        "id": profile.id,
        "name": profile.display_name,
        "description": profile.description,
        "default_profile": profile.default_profile,
        "min_highpass_hz": profile.min_highpass_hz,
        "limiter_ceiling_db": profile.limiter_ceiling_db,
        "eq_correction": [band.to_payload() for band in profile.eq_correction],
    }


def _settings_context(
    request: Request,
    *,
    settings_override: dict[str, object] | None = None,
    settings_error: str | None = None,
    network_error: str | None = None,
    network_status: dict[str, object] | None = None,
) -> dict[str, object]:
    config = request.app.state.config
    settings = dict(settings_override or request.app.state.db.get_settings())
    audio_diagnostics = request.app.state.audio.diagnostics()
    audio_profiles = request.app.state.audio_profiles
    effective_audio_profile = audio_profiles.resolve(settings)
    sound_profiles = audio_profiles.list_sound_profiles()
    speaker_profiles = audio_profiles.list_speaker_profiles()
    return {
        "settings": settings,
        "settings_error": settings_error,
        "timezone_info": timezone_context(settings.get("timezone_name")),
        "max_volume_percent": MAX_MPV_VOLUME_PERCENT,
        "audio_diagnostics": audio_diagnostics,
        "audio_output_devices": audio_diagnostics.get("output_devices", []),
        "sound_profiles": sound_profiles,
        "speaker_profiles": speaker_profiles,
        "effective_audio_profile": effective_audio_profile,
        "effective_audio_profile_payload": effective_audio_profile.to_payload(),
        "sound_profile_descriptions": {
            profile.id: _sound_profile_payload(profile)
            for profile in sound_profiles
        },
        "speaker_profile_map": {
            profile.id: _speaker_profile_payload(profile)
            for profile in speaker_profiles
        },
        "common_timezones": COMMON_TIMEZONES,
        "advanced_eq_placeholder": ADVANCED_EQ_PLACEHOLDER,
        "settings_message": request.session.pop("settings_message", None),
        "network_supported": config.is_production,
        "network_error": network_error,
        "network_status": network_status or load_network_status(config),
    }


@router.get("", response_class=HTMLResponse)
@login_required
async def settings_page(request: Request) -> HTMLResponse:
    return request.app.state.templates.TemplateResponse(
        request,
        "settings.html",
        _settings_context(request),
    )


@router.post("")
@login_required
async def update_settings(
    request: Request,
    trigger_mode: str = Form(...),
    calendar_sync_interval_seconds: int = Form(...),
    start_buffer_minutes: int = Form(...),
    end_buffer_minutes: int = Form(...),
    active_hours_enabled: str | None = Form(None),
    active_hours_start: str = Form(...),
    active_hours_end: str = Form(...),
    timezone_name: str = Form(""),
    max_event_duration_minutes: int = Form(...),
    ignore_all_day_events: str | None = Form(None),
    volume_percent: int = Form(...),
    audio_output_device: str = Form("auto"),
    sound_profile_id: str = Form(DEFAULT_SOUND_PROFILE_ID),
    speaker_profile_id: str = Form(DEFAULT_SPEAKER_PROFILE_ID),
    advanced_audio_settings_enabled: str | None = Form(None),
    advanced_audio_allow_unsafe_highpass: str | None = Form(None),
    advanced_audio_highpass_hz: str = Form(""),
    advanced_audio_low_shelf_freq_hz: str = Form(""),
    advanced_audio_low_shelf_gain_db: str = Form(""),
    advanced_audio_high_shelf_freq_hz: str = Form(""),
    advanced_audio_high_shelf_gain_db: str = Form(""),
    advanced_audio_eq_bands_json: str = Form(""),
    advanced_audio_limiter_ceiling_db: str = Form(""),
    fade_in_seconds: int = Form(...),
    fade_out_seconds: int = Form(...),
    manual_play_duration_minutes: int = Form(...),
    debug_store_event_summaries: str | None = Form(None),
) -> Response:
    db = request.app.state.db
    audio_profiles = request.app.state.audio_profiles
    profile_ids = {profile.id for profile in audio_profiles.list_sound_profiles()}
    speaker_ids = {profile.id for profile in audio_profiles.list_speaker_profiles()}

    try:
        if trigger_mode not in VALID_TRIGGER_MODES:
            raise ValueError("Choose a valid trigger mode.")
        if sound_profile_id not in profile_ids:
            raise ValueError("Choose a valid sound profile.")
        if speaker_profile_id not in speaker_ids:
            raise ValueError("Choose a valid speaker profile.")
        normalized_timezone_name = validate_timezone_name(timezone_name)
        normalized_highpass = _optional_int_field(
            advanced_audio_highpass_hz,
            label="Advanced high-pass filter",
            minimum=20,
            maximum=20000,
        )
        normalized_low_shelf_freq = _optional_int_field(
            advanced_audio_low_shelf_freq_hz,
            label="Low shelf frequency",
            minimum=20,
            maximum=20000,
        )
        normalized_low_shelf_gain = _optional_float_field(
            advanced_audio_low_shelf_gain_db,
            label="Low shelf gain",
            minimum=-18.0,
            maximum=18.0,
        )
        normalized_high_shelf_freq = _optional_int_field(
            advanced_audio_high_shelf_freq_hz,
            label="High shelf frequency",
            minimum=20,
            maximum=20000,
        )
        normalized_high_shelf_gain = _optional_float_field(
            advanced_audio_high_shelf_gain_db,
            label="High shelf gain",
            minimum=-18.0,
            maximum=18.0,
        )
        normalized_limiter = _optional_float_field(
            advanced_audio_limiter_ceiling_db,
            label="Limiter ceiling",
            minimum=-12.0,
            maximum=-0.1,
        )
        normalized_eq_bands_json = ""
        if advanced_audio_eq_bands_json.strip():
            eq_bands = parse_eq_band_payload_json(advanced_audio_eq_bands_json)
            normalized_eq_bands_json = json.dumps(
                [band.to_payload() for band in eq_bands],
                indent=2,
            )
    except (ValueError, AudioProfileValidationError) as exc:
        settings_snapshot = db.get_settings()
        settings_snapshot.update(
            {
                "trigger_mode": trigger_mode,
                "calendar_sync_interval_seconds": calendar_sync_interval_seconds,
                "start_buffer_minutes": start_buffer_minutes,
                "end_buffer_minutes": end_buffer_minutes,
                "active_hours_enabled": active_hours_enabled == "on",
                "active_hours_start": active_hours_start,
                "active_hours_end": active_hours_end,
                "timezone_name": timezone_name,
                "max_event_duration_minutes": max_event_duration_minutes,
                "ignore_all_day_events": ignore_all_day_events == "on",
                "volume_percent": _normalized_volume_percent(volume_percent),
                "audio_output_device": audio_output_device,
                "sound_profile_id": sound_profile_id,
                "speaker_profile_id": speaker_profile_id,
                "advanced_audio_settings_enabled": (
                    advanced_audio_settings_enabled == "on"
                ),
                "advanced_audio_allow_unsafe_highpass": (
                    advanced_audio_allow_unsafe_highpass == "on"
                ),
                "advanced_audio_highpass_hz": advanced_audio_highpass_hz.strip(),
                "advanced_audio_low_shelf_freq_hz": (
                    advanced_audio_low_shelf_freq_hz.strip()
                ),
                "advanced_audio_low_shelf_gain_db": (
                    advanced_audio_low_shelf_gain_db.strip()
                ),
                "advanced_audio_high_shelf_freq_hz": (
                    advanced_audio_high_shelf_freq_hz.strip()
                ),
                "advanced_audio_high_shelf_gain_db": (
                    advanced_audio_high_shelf_gain_db.strip()
                ),
                "advanced_audio_eq_bands_json": advanced_audio_eq_bands_json.strip(),
                "advanced_audio_limiter_ceiling_db": (
                    advanced_audio_limiter_ceiling_db.strip()
                ),
                "fade_in_seconds": fade_in_seconds,
                "fade_out_seconds": fade_out_seconds,
                "manual_play_duration_minutes": manual_play_duration_minutes,
                "debug_store_event_summaries": (
                    debug_store_event_summaries == "on"
                ),
            }
        )
        return request.app.state.templates.TemplateResponse(
            request,
            "settings.html",
            _settings_context(
                request,
                settings_override=settings_snapshot,
                settings_error=str(exc),
            ),
            status_code=400,
        )

    db.set_setting("trigger_mode", trigger_mode)
    db.set_setting(
        "calendar_sync_interval_seconds",
        calendar_sync_interval_seconds,
    )
    db.set_setting("start_buffer_minutes", start_buffer_minutes)
    db.set_setting("end_buffer_minutes", end_buffer_minutes)
    db.set_setting("active_hours_enabled", active_hours_enabled == "on")
    db.set_setting("active_hours_start", active_hours_start)
    db.set_setting("active_hours_end", active_hours_end)
    db.set_setting("timezone_name", normalized_timezone_name)
    db.set_setting("max_event_duration_minutes", max_event_duration_minutes)
    db.set_setting("ignore_all_day_events", ignore_all_day_events == "on")
    db.set_setting("volume_percent", _normalized_volume_percent(volume_percent))
    request.app.state.audio.set_output_device(audio_output_device)
    db.set_setting("audio_output_device", request.app.state.audio.output_device())
    db.set_setting("sound_profile_id", sound_profile_id)
    db.set_setting("speaker_profile_id", speaker_profile_id)
    db.set_setting(
        "advanced_audio_settings_enabled",
        advanced_audio_settings_enabled == "on",
    )
    db.set_setting(
        "advanced_audio_allow_unsafe_highpass",
        advanced_audio_allow_unsafe_highpass == "on",
    )
    db.set_setting("advanced_audio_highpass_hz", normalized_highpass)
    db.set_setting(
        "advanced_audio_low_shelf_freq_hz",
        normalized_low_shelf_freq,
    )
    db.set_setting(
        "advanced_audio_low_shelf_gain_db",
        normalized_low_shelf_gain,
    )
    db.set_setting(
        "advanced_audio_high_shelf_freq_hz",
        normalized_high_shelf_freq,
    )
    db.set_setting(
        "advanced_audio_high_shelf_gain_db",
        normalized_high_shelf_gain,
    )
    db.set_setting(
        "advanced_audio_eq_bands_json",
        normalized_eq_bands_json,
    )
    db.set_setting(
        "advanced_audio_limiter_ceiling_db",
        normalized_limiter,
    )
    db.set_setting("fade_in_seconds", fade_in_seconds)
    db.set_setting("fade_out_seconds", fade_out_seconds)
    db.set_setting(
        "manual_play_duration_minutes",
        manual_play_duration_minutes,
    )
    db.set_setting(
        "debug_store_event_summaries",
        debug_store_event_summaries == "on",
    )
    request.app.state.scheduler.reload_jobs()
    request.app.state.scheduler.sync_cycle()
    return RedirectResponse(url="/settings", status_code=303)


@router.post("/network", response_class=HTMLResponse)
@login_required
async def update_network_settings(
    request: Request,
    port: int = Form(...),
) -> HTMLResponse:
    config = request.app.state.config
    if not config.is_production:
        return request.app.state.templates.TemplateResponse(
            request,
            "settings.html",
            _settings_context(
                request,
                network_error=(
                    "In-app port changes are only available on Linux appliance installs."
                ),
            ),
            status_code=400,
        )
    try:
        network_status = request_port_change(config, port)
    except ValueError as exc:
        return request.app.state.templates.TemplateResponse(
            request,
            "settings.html",
            _settings_context(request, network_error=str(exc)),
            status_code=400,
        )
    if not network_status["request_pending"]:
        return request.app.state.templates.TemplateResponse(
            request,
            "settings.html",
            _settings_context(request, network_status=network_status),
        )
    return request.app.state.templates.TemplateResponse(
        request,
        "network_change_requested.html",
        {"network_status": network_status},
        status_code=202,
    )
