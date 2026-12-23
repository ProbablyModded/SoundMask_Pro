from __future__ import annotations

import json
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)

from app.audio import MAX_MPV_VOLUME_PERCENT
from app.auth import login_required
from app.display import format_datetime_label, format_time_label
from app.integrations import (
    build_ha_discovery_payloads,
    publish_mqtt_message,
    send_webhook,
)
from app.lights import LIGHT_EFFECT_CHOICES, normalize_light_color, normalize_light_effect
from app.noise_generator import (
    NOISE_TYPES,
    evaluate_calibration_dba,
    normalize_noise_type,
)
from app.timezones import localize_datetime

router = APIRouter()

SW_JS = """const CACHE_NAME = 'soundmask-shell-v2';
const SHELL_ASSETS = ['/static/favicon.svg', '/static/soundmask-logo.svg'];
self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE_NAME).then((cache) => cache.addAll(SHELL_ASSETS)).catch(() => {}));
  self.skipWaiting();
});
self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});
self.addEventListener('fetch', (event) => {
  if (event.request.method !== 'GET') return;
  const url = new URL(event.request.url);
  if (url.pathname.startsWith('/static/')) {
    event.respondWith(
      fetch(event.request)
        .then((response) => {
          if (response && response.ok) {
            const copy = response.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(event.request, copy)).catch(() => {});
          }
          return response;
        })
        .catch(() => caches.match(event.request))
    );
  }
});
"""


@router.get("/manifest.webmanifest")
async def web_manifest() -> JSONResponse:
    return JSONResponse(
        {
            "name": "SoundMask",
            "short_name": "SoundMask",
            "description": "Local-first acoustic privacy controller for counseling offices.",
            "start_url": "/kiosk",
            "display": "standalone",
            "orientation": "any",
            "background_color": "#080c13",
            "theme_color": "#0f1520",
            "icons": [
                {
                    "src": "/static/favicon.svg",
                    "sizes": "any",
                    "type": "image/svg+xml",
                    "purpose": "any maskable",
                }
            ],
        },
        media_type="application/manifest+json",
    )


@router.get("/sw.js")
async def service_worker() -> PlainTextResponse:
    return PlainTextResponse(
        SW_JS,
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache"},
    )


@router.get("/kiosk", response_class=HTMLResponse)
@login_required
async def kiosk_page(request: Request) -> HTMLResponse:
    db = request.app.state.db
    scheduler = request.app.state.scheduler
    settings = db.get_settings()
    tz_name = settings.get("timezone_name")
    status = scheduler.get_status()
    presets = db.list_sound_presets()
    fav_ids = set(db.get_favorite_preset_ids())
    favorite_presets = [p for p in presets if p.id in fav_ids] or presets[:4]
    now_utc = datetime.now(timezone.utc)
    next_label = None
    if status.get("next_block"):
        next_label = format_time_label(
            localize_datetime(status["next_block"].start_time, tz_name)
        )
    mute_label = None
    if status.get("mute_until"):
        try:
            mute_label = format_time_label(
                localize_datetime(datetime.fromisoformat(str(status["mute_until"])), tz_name)
            )
        except ValueError:
            mute_label = None
    accent = "#64d2ff"
    if status["state"] == "error":
        accent = str(settings.get("lights_error_color") or "#f87171")
    elif status.get("muted"):
        accent = str(settings.get("lights_muted_color") or "#fbbf24")
    elif status.get("ending_soon"):
        accent = str(settings.get("end_warning_led_color") or "#f59e0b")
    elif status["state"] == "playing" and status.get("manual_active"):
        accent = str(settings.get("lights_manual_color") or "#34d399")
    elif status["state"] == "playing":
        accent = str(settings.get("lights_session_color") or "#5ec8ff")
    return request.app.state.templates.TemplateResponse(
        request,
        "kiosk.html",
        {
            "settings": settings,
            "status": status,
            "favorite_presets": favorite_presets,
            "current_time_label": format_time_label(localize_datetime(now_utc, tz_name)),
            "next_label": next_label,
            "mute_label": mute_label,
            "console_accent_color": accent,
            "max_volume_percent": MAX_MPV_VOLUME_PERCENT,
            "audio_status": request.app.state.audio.status(),
        },
    )


@router.get("/scenes", response_class=HTMLResponse)
@login_required
async def scenes_page(request: Request) -> HTMLResponse:
    db = request.app.state.db
    settings = db.get_settings()
    return request.app.state.templates.TemplateResponse(
        request,
        "scenes.html",
        {
            "settings": settings,
            "presets": db.list_sound_presets(),
            "daypart_scenes": db.list_daypart_scenes(),
            "rules": db.get_title_rules(),
            "rule_bindings": db.list_rule_scene_bindings(),
            "light_effect_choices": LIGHT_EFFECT_CHOICES,
            "noise_types": NOISE_TYPES,
            "scenes_message": request.session.pop("scenes_message", None),
        },
    )


@router.post("/scenes/toggle")
def scenes_toggle(
    request: Request,
    schedule_scenes_enabled: str | None = Form(None),
) -> RedirectResponse:
    db = request.app.state.db
    db.set_setting("schedule_scenes_enabled", schedule_scenes_enabled == "on")
    request.app.state.scheduler.evaluate_playback()
    request.session["scenes_message"] = "Updated schedule-linked scene automation."
    return RedirectResponse(url="/scenes", status_code=303)


@router.post("/scenes/daypart")
def scenes_save_daypart(
    request: Request,
    name: str = Form(...),
    start_time: str = Form(...),
    end_time: str = Form(...),
    preset_id: str = Form(""),
    led_color: str = Form(""),
    led_effect: str = Form(""),
    volume_override: str = Form(""),
) -> RedirectResponse:
    db = request.app.state.db
    parsed_vol = None
    if volume_override.strip():
        try:
            parsed_vol = max(0, min(150, int(volume_override)))
        except ValueError:
            parsed_vol = None
    try:
        db.save_daypart_scene(
            name=name,
            start_time=start_time,
            end_time=end_time,
            preset_id=preset_id,
            led_color=normalize_light_color(led_color, "") if led_color.strip() else "",
            led_effect=normalize_light_effect(led_effect, "") if led_effect.strip() else "",
            volume_override=parsed_vol,
        )
        db.set_setting("schedule_scenes_enabled", True)
        request.app.state.scheduler.evaluate_playback()
        request.session["scenes_message"] = f"Saved scheduled scene '{name.strip()}'."
    except ValueError as exc:
        request.session["scenes_message"] = str(exc)
    return RedirectResponse(url="/scenes", status_code=303)


@router.post("/scenes/daypart/delete")
def scenes_delete_daypart(
    request: Request,
    scene_id: str = Form(...),
) -> RedirectResponse:
    request.app.state.db.delete_daypart_scene(scene_id)
    request.app.state.scheduler.evaluate_playback()
    request.session["scenes_message"] = "Removed scheduled scene."
    return RedirectResponse(url="/scenes", status_code=303)


@router.post("/scenes/rule-binding")
def scenes_save_rule_binding(
    request: Request,
    rule_id: int = Form(...),
    preset_id: str = Form(""),
    led_color: str = Form(""),
    led_effect: str = Form(""),
) -> RedirectResponse:
    request.app.state.db.set_rule_scene_binding(
        rule_id,
        preset_id=preset_id,
        led_color=normalize_light_color(led_color, "") if led_color.strip() else "",
        led_effect=normalize_light_effect(led_effect, "") if led_effect.strip() else "",
    )
    request.app.state.scheduler.evaluate_playback()
    request.session["scenes_message"] = "Saved rule scene binding."
    return RedirectResponse(url="/scenes", status_code=303)


@router.post("/scenes/adaptive")
def scenes_save_adaptive(
    request: Request,
    adaptive_ramp_enabled: str | None = Form(None),
    adaptive_ramp_minutes: int = Form(3),
    break_ambience_enabled: str | None = Form(None),
    break_volume_percent: int = Form(20),
    end_warning_enabled: str | None = Form(None),
    end_warning_minutes: int = Form(5),
    end_warning_chime_enabled: str | None = Form(None),
    end_warning_led_color: str = Form("#F59E0B"),
) -> RedirectResponse:
    db = request.app.state.db
    db.set_setting("adaptive_ramp_enabled", adaptive_ramp_enabled == "on")
    db.set_setting("adaptive_ramp_minutes", max(1, min(30, int(adaptive_ramp_minutes))))
    db.set_setting("break_ambience_enabled", break_ambience_enabled == "on")
    db.set_setting("break_volume_percent", max(0, min(100, int(break_volume_percent))))
    db.set_setting("end_warning_enabled", end_warning_enabled == "on")
    db.set_setting("end_warning_minutes", max(1, min(30, int(end_warning_minutes))))
    db.set_setting("end_warning_chime_enabled", end_warning_chime_enabled == "on")
    db.set_setting("end_warning_led_color", normalize_light_color(end_warning_led_color, "#F59E0B"))
    request.app.state.scheduler.evaluate_playback()
    request.session["scenes_message"] = "Saved adaptive transition & end-of-session cues."
    return RedirectResponse(url="/scenes", status_code=303)


@router.post("/scenes/noise-generator")
def scenes_save_noise_generator(
    request: Request,
    noise_gen_enabled: str | None = Form(None),
    noise_gen_type: str = Form("speech_shaped"),
    noise_gen_volume_percent: int = Form(40),
    redirect_to: str = Form("/scenes"),
) -> RedirectResponse:
    db = request.app.state.db
    db.set_setting("noise_gen_enabled", noise_gen_enabled == "on")
    db.set_setting("noise_gen_type", normalize_noise_type(noise_gen_type))
    db.set_setting("noise_gen_volume_percent", max(0, min(100, int(noise_gen_volume_percent))))
    request.app.state.scheduler.evaluate_playback()
    target = redirect_to if redirect_to in {"/scenes", "/sounds"} else "/scenes"
    msg_key = "sound_message" if target == "/sounds" else "scenes_message"
    request.session[msg_key] = "Updated procedural speech-privacy noise generator."
    return RedirectResponse(url=target, status_code=303)


@router.post("/scenes/test-chime")
def scenes_test_chime(request: Request) -> RedirectResponse:
    chime = request.app.state.scheduler.ensure_chime_asset()
    vol = max(15, min(80, int(request.app.state.db.get_setting("volume_percent", 60))))
    res = request.app.state.audio.test(chime, vol, seconds=3)
    request.session["scenes_message"] = str(res["message"])
    return RedirectResponse(url="/scenes", status_code=303)


@router.get("/calibration", response_class=HTMLResponse)
@login_required
async def calibration_page(request: Request) -> HTMLResponse:
    db = request.app.state.db
    settings = db.get_settings()
    audio_profiles = request.app.state.audio_profiles
    target_dba = float(settings.get("calibration_target_dba", 48) or 48)
    raw_last = str(settings.get("calibration_last_dba", "") or "").strip()
    evaluation = None
    if raw_last:
        try:
            evaluation = evaluate_calibration_dba(float(raw_last), target_dba)
        except ValueError:
            evaluation = None
    return request.app.state.templates.TemplateResponse(
        request,
        "calibration.html",
        {
            "settings": settings,
            "speaker_profiles": audio_profiles.list_speaker_profiles(),
            "effective_profile": audio_profiles.resolve(settings),
            "evaluation": evaluation,
            "max_volume_percent": MAX_MPV_VOLUME_PERCENT,
            "calibration_message": request.session.pop("calibration_message", None),
        },
    )


@router.post("/calibration")
def calibration_save(
    request: Request,
    speaker_profile_id: str = Form(""),
    calibration_target_dba: float = Form(48),
    calibration_last_dba: str = Form(""),
    calibration_notes: str = Form(""),
) -> RedirectResponse:
    db = request.app.state.db
    if speaker_profile_id:
        valid_ids = {p.id for p in request.app.state.audio_profiles.list_speaker_profiles()}
        if speaker_profile_id in valid_ids:
            db.set_setting("speaker_profile_id", speaker_profile_id)
    clamped_target = max(30.0, min(65.0, float(calibration_target_dba)))
    db.set_setting("calibration_target_dba", round(clamped_target, 1))
    cleaned_last = calibration_last_dba.strip()
    if cleaned_last:
        try:
            measured = max(20.0, min(90.0, float(cleaned_last)))
            db.set_setting("calibration_last_dba", round(measured, 1))
            tz_name = db.get_setting("timezone_name", "system")
            db.set_setting(
                "calibration_last_at",
                format_datetime_label(localize_datetime(datetime.now(timezone.utc), tz_name)) or "",
            )
        except ValueError:
            request.session["calibration_message"] = "Enter a valid numeric dBA reading."
            return RedirectResponse(url="/calibration", status_code=303)
    db.set_setting("calibration_notes", calibration_notes.strip()[:400])
    request.session["calibration_message"] = "Saved acoustic calibration profile & SPL reading."
    return RedirectResponse(url="/calibration", status_code=303)


@router.post("/calibration/test-tone")
def calibration_test_tone(request: Request) -> RedirectResponse:
    tone = request.app.state.scheduler.ensure_calibration_asset()
    vol = int(request.app.state.db.get_setting("volume_percent", 60))
    res = request.app.state.audio.test(tone, vol, seconds=12)
    request.session["calibration_message"] = str(res["message"])
    return RedirectResponse(url="/calibration", status_code=303)


@router.get("/settings/backup/export")
@login_required
async def backup_export(request: Request) -> Response:
    bundle = request.app.state.db.export_backup_bundle()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    content = json.dumps(bundle, indent=2, sort_keys=True) + "\n"
    return Response(
        content=content,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="soundmask-backup-{stamp}.json"'
        },
    )


@router.post("/settings/backup/import")
def backup_import(
    request: Request,
    backup_file: UploadFile = File(...),
) -> RedirectResponse:
    raw = backup_file.file.read(5 * 1024 * 1024 + 1)
    if len(raw) > 5 * 1024 * 1024:
        request.session["settings_message"] = "Backup JSON exceeds 5 MB limit."
        return RedirectResponse(url="/settings", status_code=303)
    try:
        bundle = json.loads(raw.decode("utf-8"))
        counts = request.app.state.db.import_backup_bundle(bundle)
        request.app.state.scheduler.reload_jobs()
        request.app.state.scheduler.sync_cycle()
        request.session["settings_message"] = (
            f"Restored {counts['settings']} settings, {counts['presets']} presets, "
            f"{counts['daypart_scenes']} scheduled scenes, and {counts['rules']} rules."
        )
    except Exception as exc:
        request.session["settings_message"] = f"Backup import failed: {exc}"
    return RedirectResponse(url="/settings", status_code=303)


@router.post("/settings/integrations")
def save_integrations(
    request: Request,
    api_enabled: str | None = Form(None),
    webhook_url: str = Form(""),
    webhook_secret: str = Form(""),
    mqtt_enabled: str | None = Form(None),
    mqtt_host: str = Form(""),
    mqtt_port: int = Form(1883),
    mqtt_topic_prefix: str = Form("soundmask"),
    mqtt_username: str = Form(""),
    mqtt_password: str = Form(""),
) -> RedirectResponse:
    db = request.app.state.db
    enabled = api_enabled == "on"
    db.set_setting("api_enabled", enabled)
    if enabled and not str(db.get_setting("api_token", "") or "").strip():
        db.set_setting("api_token", secrets.token_urlsafe(24))
    db.set_setting("webhook_url", webhook_url.strip())
    if webhook_secret.strip():
        db.set_setting("webhook_secret", webhook_secret.strip())
    db.set_setting("mqtt_enabled", mqtt_enabled == "on")
    db.set_setting("mqtt_host", mqtt_host.strip())
    db.set_setting("mqtt_port", max(1, min(65535, int(mqtt_port))))
    db.set_setting("mqtt_topic_prefix", mqtt_topic_prefix.strip("/ ") or "soundmask")
    db.set_setting("mqtt_username", mqtt_username.strip())
    if mqtt_password.strip():
        db.set_setting("mqtt_password", mqtt_password.strip())
    request.session["settings_message"] = "Saved API, webhook & Home Assistant MQTT settings."
    return RedirectResponse(url="/settings", status_code=303)


@router.post("/settings/integrations/rotate-token")
def rotate_api_token(request: Request) -> RedirectResponse:
    db = request.app.state.db
    db.set_setting("api_token", secrets.token_urlsafe(24))
    db.set_setting("api_enabled", True)
    request.session["settings_message"] = "Rotated local REST API Bearer token."
    return RedirectResponse(url="/settings", status_code=303)


@router.post("/settings/integrations/test-webhook")
def test_webhook_endpoint(request: Request) -> RedirectResponse:
    settings = request.app.state.db.get_settings()
    ok, detail = send_webhook(
        str(settings.get("webhook_url") or ""),
        {"event": "test", "message": "SoundMask webhook connectivity check"},
        secret=str(settings.get("webhook_secret") or ""),
    )
    request.session["settings_message"] = (
        f"Webhook test succeeded ({detail})." if ok else f"Webhook test failed: {detail}"
    )
    return RedirectResponse(url="/settings", status_code=303)


@router.post("/settings/integrations/test-mqtt")
def test_mqtt_endpoint(request: Request) -> RedirectResponse:
    settings = request.app.state.db.get_settings()
    prefix = str(settings.get("mqtt_topic_prefix") or "soundmask").strip("/ ") or "soundmask"
    host = str(settings.get("mqtt_host") or "")
    port = int(settings.get("mqtt_port", 1883) or 1883)
    user = str(settings.get("mqtt_username") or "")
    pw = str(settings.get("mqtt_password") or "")
    for topic, payload in build_ha_discovery_payloads(prefix).items():
        ok, detail = publish_mqtt_message(
            host, port, topic, payload, username=user, password=pw, retain=True
        )
        if not ok:
            request.session["settings_message"] = f"MQTT discovery failed: {detail}"
            return RedirectResponse(url="/settings", status_code=303)
    ok, detail = publish_mqtt_message(
        host,
        port,
        f"{prefix}/state",
        {
            "state": request.app.state.scheduler.get_status()["state"],
            "active_sound": request.app.state.scheduler.get_status()["active_sound"],
            "volume_percent": settings.get("volume_percent", 70),
            "muted": bool(request.app.state.scheduler.get_status().get("muted")),
        },
        username=user,
        password=pw,
        retain=True,
    )
    request.session["settings_message"] = (
        "Published Home Assistant MQTT discovery & current state." if ok else f"MQTT state publish failed: {detail}"
    )
    return RedirectResponse(url="/settings", status_code=303)
