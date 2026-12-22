from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from app.audio import DEFAULT_VOLUME_PERCENT, MAX_MPV_VOLUME_PERCENT
from app.auth import login_required
from app.dashboard_health import build_dashboard_health
from app.display import format_datetime_label, format_time_label
from app.lights import normalize_light_settings
from app.schedule_views import build_schedule_view
from app.timezones import localize_datetime

router = APIRouter()


def _normalized_volume_percent(raw_value: int) -> int:
    return max(0, min(int(raw_value), MAX_MPV_VOLUME_PERCENT))


def _request_prefers_json(request: Request) -> bool:
    accept_header = request.headers.get("accept", "")
    requested_with = request.headers.get("x-requested-with", "")
    return (
        "application/json" in accept_header.lower()
        or requested_with.lower() == "xmlhttprequest"
    )


def _dashboard_accent_color(settings: dict[str, object], status: dict[str, object]) -> str:
    light_settings = normalize_light_settings(settings)
    state = str(status.get("state") or "idle")
    if state == "error":
        return str(light_settings["lights_error_color"])
    if status.get("muted"):
        return str(light_settings["lights_muted_color"])
    if status.get("ending_soon"):
        return str(settings.get("end_warning_led_color") or "#F59E0B")
    if state == "playing" and status.get("manual_active"):
        return str(light_settings["lights_manual_color"])
    if state == "playing":
        return str(light_settings["lights_session_color"])
    return "#5ec8ff"


def _localized_iso_label(raw_iso: str | None, timezone_name: str | None, *, time_only: bool = False) -> str | None:
    if not raw_iso:
        return None
    try:
        parsed = datetime.fromisoformat(str(raw_iso))
    except ValueError:
        return None
    localized = localize_datetime(parsed, timezone_name)
    return format_time_label(localized) if time_only else format_datetime_label(localized)


@router.get("/", response_class=HTMLResponse)
@login_required
async def dashboard(request: Request) -> HTMLResponse:
    db = request.app.state.db
    scheduler = request.app.state.scheduler
    settings = db.get_settings()
    timezone_name = settings.get("timezone_name")
    audio = request.app.state.audio
    status = scheduler.get_status()
    now_utc = datetime.now(timezone.utc)
    current_datetime_label = format_datetime_label(
        localize_datetime(now_utc, timezone_name)
    )
    next_block_label = None
    next_block_iso = None
    if status["next_block"]:
        next_block_iso = status["next_block"].start_time.isoformat()
        next_start = localize_datetime(status["next_block"].start_time, timezone_name)
        next_block_label = format_datetime_label(next_start)
    active_block_end_iso = (
        status["active_block"].end_time.isoformat()
        if status.get("active_block")
        else None
    )
    mute_until_label = _localized_iso_label(
        status.get("mute_until"), timezone_name, time_only=True
    )
    manual_play_until_label = _localized_iso_label(
        status.get("manual_play_until"), timezone_name, time_only=True
    )
    can_mute_current_session = scheduler.current_session_mute_until() is not None
    effective_audio_profile = request.app.state.audio_profiles.resolve(settings)
    light_controller = getattr(request.app.state, "light_controller", None)
    light_status = (
        light_controller.status(settings)
        if light_controller is not None
        else None
    )
    fav_ids = set(db.get_favorite_preset_ids())
    all_presets = db.list_sound_presets()
    favorite_presets = [preset for preset in all_presets if preset.id in fav_ids]
    return request.app.state.templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "settings": settings,
            "status": status,
            "favorite_presets": favorite_presets,
            "current_datetime_label": current_datetime_label,
            "current_time_iso": now_utc.isoformat(),
            "next_block_label": next_block_label,
            "next_block_iso": next_block_iso,
            "active_block_end_iso": active_block_end_iso,
            "mute_until_label": mute_until_label,
            "manual_play_until_label": manual_play_until_label,
            "can_mute_current_session": can_mute_current_session,
            "schedule_view": build_schedule_view(
                list(scheduler.current_blocks),
                timezone_name=timezone_name,
            ),
            "fake_blocks": db.get_state("fake_blocks", []),
            "audio_status": audio.status(),
            "audio_diagnostics": audio.diagnostics(),
            "effective_audio_profile": effective_audio_profile,
            "light_status": light_status,
            "console_accent_color": _dashboard_accent_color(settings, status),
            "health_summary": build_dashboard_health(
                request.app.state.config,
                scheduler,
                audio,
                timezone_name=timezone_name,
            ),
            "max_volume_percent": MAX_MPV_VOLUME_PERCENT,
        },
    )


@router.get("/actions/status", response_class=JSONResponse)
@login_required
async def dashboard_status(request: Request) -> JSONResponse:
    db = request.app.state.db
    scheduler = request.app.state.scheduler
    settings = db.get_settings()
    timezone_name = settings.get("timezone_name")
    status = scheduler.get_status()
    now_utc = datetime.now(timezone.utc)
    next_block_iso = (
        status["next_block"].start_time.isoformat()
        if status.get("next_block")
        else None
    )
    next_block_label = (
        format_datetime_label(
            localize_datetime(status["next_block"].start_time, timezone_name)
        )
        if status.get("next_block")
        else None
    )
    active_block_end_iso = (
        status["active_block"].end_time.isoformat()
        if status.get("active_block")
        else None
    )
    return JSONResponse(
        {
            "state": status["state"],
            "detail": status["detail"],
            "muted": bool(status.get("muted")),
            "mute_until": status.get("mute_until"),
            "mute_until_label": _localized_iso_label(
                status.get("mute_until"), timezone_name, time_only=True
            ),
            "manual_active": bool(status.get("manual_active")),
            "manual_play_until": status.get("manual_play_until"),
            "manual_play_until_label": _localized_iso_label(
                status.get("manual_play_until"), timezone_name, time_only=True
            ),
            "active_sound": status["active_sound"],
            "active_scene_name": status.get("active_scene_name", ""),
            "ending_soon": bool(status.get("ending_soon")),
            "layer_count": status.get("layer_count", 0),
            "volume_percent": status["volume_percent"],
            "effective_volume_percent": status.get(
                "effective_volume_percent", status["volume_percent"]
            ),
            "noise_gen_enabled": bool(status.get("noise_gen_enabled")),
            "noise_gen_type": status.get("noise_gen_type", "speech_shaped"),
            "current_time_iso": now_utc.isoformat(),
            "current_datetime_label": format_datetime_label(
                localize_datetime(now_utc, timezone_name)
            ),
            "next_block_iso": next_block_iso,
            "next_block_label": next_block_label,
            "active_block_end_iso": active_block_end_iso,
            "can_mute_current_session": scheduler.current_session_mute_until() is not None,
            "accent_color": _dashboard_accent_color(settings, status),
            "lights_enabled": status.get("lights_enabled", False),
            "lights_scene": status.get("lights_scene", "off"),
            "last_sync_ok": status.get("last_sync_ok", False),
            "last_sync_message": status.get("last_sync_message", ""),
        }
    )


@router.post("/actions/manual-play")
@login_required
async def manual_play(request: Request) -> RedirectResponse:
    request.app.state.scheduler.manual_play()
    return RedirectResponse(url="/", status_code=303)


@router.post("/actions/manual-stop")
@login_required
async def manual_stop(request: Request) -> RedirectResponse:
    request.app.state.scheduler.manual_stop()
    return RedirectResponse(url="/", status_code=303)


@router.post("/actions/mute")
@login_required
async def mute(request: Request, minutes: int = Form(30)) -> RedirectResponse:
    request.app.state.scheduler.mute_for(minutes)
    return RedirectResponse(url="/", status_code=303)


@router.post("/actions/mute-current-session")
@login_required
async def mute_current_session(request: Request) -> RedirectResponse:
    request.app.state.scheduler.mute_current_session()
    return RedirectResponse(url="/", status_code=303)


@router.post("/actions/unmute")
@login_required
async def unmute(request: Request) -> RedirectResponse:
    request.app.state.scheduler.clear_mute()
    return RedirectResponse(url="/", status_code=303)


@router.post("/actions/test-sound")
@login_required
async def test_sound(request: Request) -> RedirectResponse:
    db = request.app.state.db
    mix_layers = db.resolve_sound_mix_layers()
    settings = db.get_settings()
    sound_source = None
    if mix_layers:
        try:
            sound_source = request.app.state.sound_mixer.playback_source(
                mix_layers,
                settings=settings,
            )
            request.app.state.audio.clear_error()
        except RuntimeError as exc:
            request.app.state.audio.report_error(str(exc))
    if sound_source and sound_source.exists():
        request.app.state.audio.test(
            sound_source,
            int(db.get_setting("volume_percent", DEFAULT_VOLUME_PERCENT)),
        )
    return RedirectResponse(url="/", status_code=303)


@router.post("/actions/volume")
@login_required
async def update_volume(
    request: Request,
    volume_percent: int = Form(...),
) -> Response:
    db = request.app.state.db
    normalized_volume = _normalized_volume_percent(volume_percent)
    db.set_setting("volume_percent", normalized_volume)

    audio = request.app.state.audio
    if audio.is_playing():
        if audio.status().get("backend") == "mpv":
            audio.set_volume(normalized_volume)
        else:
            audio.stop()
            request.app.state.scheduler.evaluate_playback()

    if _request_prefers_json(request):
        return JSONResponse(
            {
                "ok": True,
                "volume_percent": normalized_volume,
                "playing": audio.is_playing(),
                "backend": audio.status().get("backend"),
            }
        )

    return RedirectResponse(url="/", status_code=303)


@router.post("/actions/fake-block")
@login_required
async def create_fake_block(
    request: Request,
    start_in_minutes: int = Form(1),
    duration_minutes: int = Form(2),
) -> RedirectResponse:
    request.app.state.scheduler.add_fake_block(start_in_minutes, duration_minutes)
    return RedirectResponse(url="/", status_code=303)


@router.post("/actions/fake-blocks/clear")
@login_required
async def clear_fake_blocks(request: Request) -> RedirectResponse:
    request.app.state.scheduler.clear_fake_blocks()
    return RedirectResponse(url="/", status_code=303)
