from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.auth import login_required
from app.lights import normalize_light_color
from app.models import SoundMixLayer
from app.timezones import timezone_dropdown_options, validate_timezone_name

router = APIRouter(prefix="/welcome")

SPACE_PRESETS: dict[str, dict[str, Any]] = {
    "counseling": {
        "label": "Counseling / Therapy Office",
        "subtitle": "Warm, private speech masking with soft fades",
        "sound_profile_id": "natural",
        "target_dba": 48.0,
        "start_buffer": 2,
        "end_buffer": 3,
    },
    "open_office": {
        "label": "Open Office / Waiting Room",
        "subtitle": "Steady midrange coverage to soften chatter",
        "sound_profile_id": "speech_privacy",
        "target_dba": 50.0,
        "start_buffer": 1,
        "end_buffer": 2,
    },
    "home_study": {
        "label": "Home Office / Study",
        "subtitle": "Gentle focus ambience with softer highs",
        "sound_profile_id": "night_gentle",
        "target_dba": 44.0,
        "start_buffer": 0,
        "end_buffer": 1,
    },
    "custom": {
        "label": "Something Else",
        "subtitle": "Balanced starting point you can fine-tune anytime",
        "sound_profile_id": "natural",
        "target_dba": 48.0,
        "start_buffer": 2,
        "end_buffer": 3,
    },
}

SOUND_MOODS: list[dict[str, Any]] = [
    {
        "id": "gentle_rain",
        "title": "Gentle Rain",
        "subtitle": "Cozy, natural, and soothing",
        "badge": "Most popular",
        "noise_enabled": False,
        "noise_type": "pink",
        "noise_level": 25,
        "preferred_names": [("Rain", 100)],
        "accent": "#5ec8ff",
    },
    {
        "id": "deep_privacy",
        "title": "Deep Privacy",
        "subtitle": "Warm rumble tuned to cover voices",
        "badge": "Best for walls",
        "noise_enabled": True,
        "noise_type": "speech_shaped",
        "noise_level": 45,
        "preferred_names": [("Brown Noise", 80)],
        "accent": "#818cf8",
    },
    {
        "id": "forest_calm",
        "title": "Forest Calm",
        "subtitle": "Soft rain layered with distant birds",
        "badge": "Uplifting",
        "noise_enabled": False,
        "noise_type": "pink",
        "noise_level": 20,
        "preferred_names": [("Rain", 78), ("Birds", 40)],
        "accent": "#34d399",
    },
    {
        "id": "pure_masking",
        "title": "Classic Pink Noise",
        "subtitle": "Smooth, non-repeating studio blanket",
        "badge": "Zero loops",
        "noise_enabled": True,
        "noise_type": "pink",
        "noise_level": 75,
        "preferred_names": [],
        "accent": "#fbbf24",
    },
]

LED_THEMES: list[dict[str, str]] = [
    {"id": "calm_blue", "label": "Calm Blue", "color": "#2D9BF0", "effect": "solid"},
    {"id": "soft_sage", "label": "Soft Sage", "color": "#10B981", "effect": "solid"},
    {"id": "warm_amber", "label": "Warm Amber", "color": "#F59E0B", "effect": "pulse"},
    {"id": "twilight", "label": "Twilight Indigo", "color": "#818CF8", "effect": "pulse"},
]


def _resolve_mood_layers(db, mood_id: str) -> tuple[list[SoundMixLayer], dict[str, Any]]:
    mood = next((item for item in SOUND_MOODS if item["id"] == mood_id), SOUND_MOODS[0])
    sounds_by_name = {sound.display_name.casefold(): sound for sound in db.list_sounds()}
    layers: list[SoundMixLayer] = []
    for target_name, volume in mood["preferred_names"]:
        match = sounds_by_name.get(target_name.casefold())
        if match is not None:
            layers.append(SoundMixLayer(sound_id=match.id, volume_percent=volume))
    if not layers and not mood["noise_enabled"]:
        all_sounds = db.list_sounds()
        if all_sounds:
            layers.append(SoundMixLayer(sound_id=all_sounds[0].id, volume_percent=100))
    return layers, mood


@router.get("", response_class=HTMLResponse)
@login_required
async def welcome_page(request: Request) -> HTMLResponse:
    db = request.app.state.db
    settings = db.get_settings()
    sound_preview_ids = {
        sound.display_name: sound.id for sound in db.list_sounds()
    }
    timezone_options, selected_timezone = timezone_dropdown_options(
        settings.get("timezone_name")
    )
    return request.app.state.templates.TemplateResponse(
        request,
        "welcome.html",
        {
            "settings": settings,
            "space_presets": SPACE_PRESETS,
            "sound_moods": SOUND_MOODS,
            "led_themes": LED_THEMES,
            "sound_preview_ids": sound_preview_ids,
            "timezone_options": timezone_options,
            "selected_timezone": selected_timezone,
        },
    )


@router.post("/complete")
def welcome_complete(
    request: Request,
    space_type: str = Form("counseling"),
    timezone_name: str = Form(""),
    active_hours_start: str = Form("07:00"),
    active_hours_end: str = Form("21:00"),
    sound_mood: str = Form("gentle_rain"),
    volume_percent: int = Form(60),
    trigger_choice: str = Form("fake"),
    ics_url: str = Form(""),
    buffer_preset: str = Form("recommended"),
    lights_enabled: str | None = Form(None),
    lights_v4_matrix: str | None = Form(None),
    led_theme_color: str = Form("#2D9BF0"),
    led_theme_effect: str = Form("solid"),
    end_cue_enabled: str | None = Form(None),
) -> RedirectResponse:
    db = request.app.state.db
    if not db.get_setting("admin_password_hash"):
        return RedirectResponse(url="/setup", status_code=303)
    if not request.session.get("authenticated"):
        return RedirectResponse(url="/login", status_code=303)

    space = SPACE_PRESETS.get(space_type, SPACE_PRESETS["counseling"])
    db.set_setting("sound_profile_id", space["sound_profile_id"])
    db.set_setting("calibration_target_dba", space["target_dba"])

    cleaned_tz = timezone_name.strip()
    if cleaned_tz:
        try:
            db.set_setting("timezone_name", validate_timezone_name(cleaned_tz))
        except ValueError:
            pass

    if active_hours_start.strip():
        db.set_setting("active_hours_start", active_hours_start.strip())
    if active_hours_end.strip():
        db.set_setting("active_hours_end", active_hours_end.strip())
    db.set_setting("active_hours_enabled", True)

    clamped_vol = max(0, min(120, int(volume_percent)))
    db.set_setting("volume_percent", clamped_vol)

    layers, mood = _resolve_mood_layers(db, sound_mood)
    db.set_sound_mix_layers(layers)
    if layers:
        db.set_active_sound(layers[0].sound_id)
    db.set_setting("noise_gen_enabled", bool(mood["noise_enabled"]))
    db.set_setting("noise_gen_type", mood["noise_type"])
    db.set_setting("noise_gen_volume_percent", mood["noise_level"])

    buffers = {
        "none": (0, 0),
        "recommended": (2, 3),
        "extra": (5, 5),
    }
    start_buf, end_buf = buffers.get(buffer_preset, (2, 3))
    db.set_setting("start_buffer_minutes", start_buf)
    db.set_setting("end_buffer_minutes", end_buf)

    if trigger_choice == "ics":
        db.set_setting("calendar_source", "ics")
        db.set_setting("trigger_mode", "freebusy")
        cleaned_ics = ics_url.strip()
        if cleaned_ics:
            db.add_ics_feed("Office Calendar", cleaned_ics)
    else:
        db.set_setting("trigger_mode", "fake")

    db.set_setting("lights_enabled", lights_enabled == "on")
    if lights_v4_matrix == "on":
        db.set_setting("lights_led_count", 109)
        db.set_setting("lights_baud_rate", 115200)
    db.set_setting("lights_session_color", normalize_light_color(led_theme_color, "#2D9BF0"))
    effect = led_theme_effect.strip().lower()
    if effect not in {"off", "solid", "pulse", "rainbow"}:
        effect = "solid"
    db.set_setting("lights_session_effect", effect)

    enable_cue = end_cue_enabled == "on"
    db.set_setting("end_warning_enabled", enable_cue)
    db.set_setting("end_warning_chime_enabled", enable_cue)
    db.set_setting("adaptive_ramp_enabled", True)
    db.set_setting("onboarding_completed", True)

    request.app.state.scheduler.sync_cycle()
    return RedirectResponse(url="/", status_code=303)


@router.post("/skip")
def welcome_skip(request: Request) -> RedirectResponse:
    db = request.app.state.db
    if not db.get_setting("admin_password_hash"):
        return RedirectResponse(url="/setup", status_code=303)
    if not request.session.get("authenticated"):
        return RedirectResponse(url="/login", status_code=303)
    db.set_setting("onboarding_completed", True)
    return RedirectResponse(url="/", status_code=303)
