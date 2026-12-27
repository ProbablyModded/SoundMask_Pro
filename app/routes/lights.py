from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.auth import login_required
from app.lights import (
    LIGHT_EFFECT_CHOICES,
    LIGHT_SCENES,
    normalize_light_color,
    normalize_light_effect,
    normalize_light_int,
    normalize_light_port,
    normalize_light_settings,
)


router = APIRouter(prefix="/lights")


def _lights_context(request: Request) -> dict[str, object]:
    settings = normalize_light_settings(request.app.state.db.get_settings())
    light_controller = request.app.state.light_controller
    controller_status = light_controller.status(settings)
    firmware_status = request.app.state.light_firmware.status(
        settings,
        light_controller,
    )
    return {
        "settings": settings,
        "light_status": controller_status,
        "firmware_status": firmware_status,
        "light_effect_choices": LIGHT_EFFECT_CHOICES,
        "light_scenes": LIGHT_SCENES,
        "light_scenes_meta": [
            {
                "key": key,
                "label": label,
                "color": settings[f"lights_{key}_color"],
                "effect": settings[f"lights_{key}_effect"],
            }
            for key, label in LIGHT_SCENES
        ],
        "lights_message": request.session.pop("lights_message", None),
    }


def _lights_settings_from_form(request: Request, form) -> dict[str, object]:
    db = request.app.state.db
    return normalize_light_settings(
        {
            **db.get_settings(),
            "lights_enabled": form.get("lights_enabled") == "on",
            "lights_serial_port": normalize_light_port(form.get("lights_serial_port")),
            "lights_baud_rate": normalize_light_int(
                form.get("lights_baud_rate"),
                minimum=9600,
                maximum=921600,
                default=115200,
            ),
            "lights_led_count": normalize_light_int(
                form.get("lights_led_count"),
                minimum=1,
                maximum=300,
                default=30,
            ),
            "lights_brightness_percent": normalize_light_int(
                form.get("lights_brightness_percent"),
                minimum=0,
                maximum=100,
                default=60,
            ),
            "lights_transition_ms": normalize_light_int(
                form.get("lights_transition_ms"),
                minimum=100,
                maximum=5000,
                default=700,
            ),
            **{
                f"lights_{scene_key}_color": normalize_light_color(
                    form.get(f"lights_{scene_key}_color")
                )
                for scene_key, _label in LIGHT_SCENES
            },
            **{
                f"lights_{scene_key}_effect": normalize_light_effect(
                    form.get(f"lights_{scene_key}_effect")
                )
                for scene_key, _label in LIGHT_SCENES
            },
        }
    )


@router.get("", response_class=HTMLResponse)
@login_required
async def lights_page(request: Request) -> HTMLResponse:
    return request.app.state.templates.TemplateResponse(
        request,
        "lights.html",
        _lights_context(request),
    )


@router.post("")
@login_required
async def update_lights(request: Request) -> RedirectResponse:
    form = await request.form()
    db = request.app.state.db
    settings = _lights_settings_from_form(request, form)

    for key, value in settings.items():
        if key.startswith("lights_"):
            db.set_setting(key, value)

    request.app.state.scheduler.evaluate_playback()
    request.session["lights_message"] = "Saved the light controller settings."
    return RedirectResponse(url="/lights", status_code=303)


@router.post("/preview")
@login_required
async def preview_lights(
    request: Request,
    scene: str = Form(...),
) -> RedirectResponse:
    form = await request.form()
    settings = _lights_settings_from_form(request, form)
    result = request.app.state.light_controller.preview_scene(settings, scene)
    request.session["lights_message"] = str(result["message"])
    return RedirectResponse(url="/lights", status_code=303)


@router.post("/install-tools")
@login_required
async def install_lights_tools(request: Request) -> RedirectResponse:
    result = request.app.state.light_firmware.install_toolchain_async()
    request.session["lights_message"] = str(result["message"])
    return RedirectResponse(url="/lights", status_code=303)


@router.post("/flash")
@login_required
async def flash_lights_controller(request: Request) -> RedirectResponse:
    form = await request.form()
    settings = _lights_settings_from_form(request, form)
    result = request.app.state.light_firmware.flash(
        settings,
        request.app.state.light_controller,
    )
    request.session["lights_message"] = str(result["message"])
    return RedirectResponse(url="/lights", status_code=303)
