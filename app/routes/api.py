from __future__ import annotations

import hmac
from typing import Any

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import JSONResponse

from app.audio import MAX_MPV_VOLUME_PERCENT
from app.integrations import build_ha_discovery_payloads

router = APIRouter(prefix="/api/v1")


def _require_bearer_token(request: Request) -> None:
    db = request.app.state.db
    if not bool(db.get_setting("api_enabled", False)):
        raise HTTPException(status_code=403, detail="Local API is disabled in Settings.")
    expected = str(db.get_setting("api_token", "") or "").strip()
    if not expected:
        raise HTTPException(status_code=403, detail="Local API token is not configured.")
    auth_header = request.headers.get("authorization", "")
    scheme, _, token = auth_header.partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(token.strip(), expected):
        raise HTTPException(status_code=401, detail="Invalid or missing Bearer token.")


def _serialize_status(request: Request) -> dict[str, Any]:
    status = request.app.state.scheduler.get_status()
    return {
        "state": status["state"],
        "reason": status["detail"],
        "muted": bool(status.get("muted")),
        "mute_until": status.get("mute_until"),
        "manual_active": bool(status.get("manual_active")),
        "manual_play_until": status.get("manual_play_until"),
        "ending_soon": bool(status.get("ending_soon")),
        "active_sound": status["active_sound"],
        "active_scene_name": status.get("active_scene_name", ""),
        "layer_count": status.get("layer_count", 0),
        "volume_percent": status["volume_percent"],
        "effective_volume_percent": status.get(
            "effective_volume_percent", status["volume_percent"]
        ),
        "lights_enabled": bool(status.get("lights_enabled")),
        "lights_scene": status.get("lights_scene", "off"),
        "noise_gen_enabled": bool(status.get("noise_gen_enabled")),
        "noise_gen_type": status.get("noise_gen_type", "speech_shaped"),
        "next_block_start": (
            status["next_block"].start_time.isoformat()
            if status.get("next_block")
            else None
        ),
        "active_block_end": (
            status["active_block"].end_time.isoformat()
            if status.get("active_block")
            else None
        ),
    }


@router.get("/status")
def api_status(request: Request) -> JSONResponse:
    _require_bearer_token(request)
    return JSONResponse(_serialize_status(request))


@router.post("/play")
def api_play(request: Request, payload: dict[str, Any] = Body(default={})) -> JSONResponse:
    _require_bearer_token(request)
    db = request.app.state.db
    minutes = payload.get("minutes")
    if minutes is not None:
        try:
            clamped = max(1, min(720, int(minutes)))
            db.set_setting("manual_play_duration_minutes", clamped)
        except (TypeError, ValueError):
            pass
    request.app.state.scheduler.manual_play()
    return JSONResponse(_serialize_status(request))


@router.post("/stop")
def api_stop(request: Request) -> JSONResponse:
    _require_bearer_token(request)
    request.app.state.scheduler.manual_stop()
    return JSONResponse(_serialize_status(request))


@router.post("/mute")
def api_mute(request: Request, payload: dict[str, Any] = Body(default={})) -> JSONResponse:
    _require_bearer_token(request)
    try:
        minutes = max(1, min(480, int(payload.get("minutes", 30))))
    except (TypeError, ValueError):
        minutes = 30
    request.app.state.scheduler.mute_for(minutes)
    return JSONResponse(_serialize_status(request))


@router.post("/unmute")
def api_unmute(request: Request) -> JSONResponse:
    _require_bearer_token(request)
    request.app.state.scheduler.clear_mute()
    return JSONResponse(_serialize_status(request))


@router.post("/volume")
def api_volume(request: Request, payload: dict[str, Any] = Body(...)) -> JSONResponse:
    _require_bearer_token(request)
    try:
        raw_vol = int(payload["volume_percent"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Provide integer volume_percent.") from exc
    clamped = max(0, min(MAX_MPV_VOLUME_PERCENT, raw_vol))
    request.app.state.db.set_setting("volume_percent", clamped)
    audio = request.app.state.audio
    if audio.is_playing():
        audio.set_volume(clamped)
    request.app.state.scheduler.evaluate_playback()
    return JSONResponse(_serialize_status(request))


@router.get("/presets")
def api_presets(request: Request) -> JSONResponse:
    _require_bearer_token(request)
    db = request.app.state.db
    favorites = set(db.get_favorite_preset_ids())
    return JSONResponse(
        {
            "presets": [
                {
                    "id": preset.id,
                    "name": preset.name,
                    "layer_count": len(preset.layers),
                    "favorite": preset.id in favorites,
                }
                for preset in db.list_sound_presets()
            ]
        }
    )


@router.post("/preset/{preset_id}")
def api_apply_preset(request: Request, preset_id: str) -> JSONResponse:
    _require_bearer_token(request)
    db = request.app.state.db
    preset = db.get_sound_preset(preset_id)
    if preset is None:
        raise HTTPException(status_code=404, detail="Preset not found.")
    db.set_sound_mix_layers(preset.layers)
    request.app.state.scheduler.evaluate_playback()
    return JSONResponse(_serialize_status(request))


@router.post("/lights/preview")
def api_lights_preview(request: Request, payload: dict[str, Any] = Body(default={})) -> JSONResponse:
    _require_bearer_token(request)
    scene = str(payload.get("scene") or "session").strip().lower()
    if scene not in {"session", "manual", "muted", "idle", "error", "off"}:
        raise HTTPException(status_code=400, detail="Invalid scene key.")
    result = request.app.state.light_controller.preview_scene(
        request.app.state.db.get_settings(),
        scene,
    )
    return JSONResponse(result)


@router.get("/home-assistant/discovery")
def api_ha_discovery(request: Request) -> JSONResponse:
    _require_bearer_token(request)
    prefix = str(request.app.state.db.get_setting("mqtt_topic_prefix", "soundmask") or "soundmask")
    return JSONResponse(build_ha_discovery_payloads(prefix))
