from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from app.auth import login_required
from app.display import format_datetime_label
from app.timezones import localize_datetime
from app.update_manager import (
    check_for_updates,
    dismiss_update_prompt,
    load_status,
    request_install,
)

router = APIRouter(prefix="/updates")


def _update_timestamp_label(
    value: datetime | str | None,
    timezone_name: str | None,
) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return format_datetime_label(value)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return format_datetime_label(localize_datetime(value, timezone_name))


def _update_status_payload(request: Request) -> dict[str, object]:
    settings = request.app.state.db.get_settings()
    timezone_name = settings.get("timezone_name")
    update_status = load_status(request.app.state.config)
    update_status["last_checked_label"] = _update_timestamp_label(
        update_status.get("last_checked_at"),
        timezone_name,
    )
    update_status["last_install_label"] = _update_timestamp_label(
        update_status.get("last_install_at"),
        timezone_name,
    )
    return update_status


@router.get("", response_class=HTMLResponse)
@login_required
async def updates_page(request: Request) -> HTMLResponse:
    auto_check = bool(request.app.state.db.get_setting("auto_update_check_enabled", True))
    return request.app.state.templates.TemplateResponse(
        request,
        "updates.html",
        {
            "update_status": _update_status_payload(request),
            "auto_update_check_enabled": auto_check,
        },
    )


@router.get("/status", response_class=JSONResponse)
@login_required
async def updates_status(request: Request) -> JSONResponse:
    payload = _update_status_payload(request)
    payload["auto_update_check_enabled"] = bool(
        request.app.state.db.get_setting("auto_update_check_enabled", True)
    )
    return JSONResponse(payload)


@router.post("/check")
def queue_update_check(request: Request) -> RedirectResponse:
    if not request.app.state.db.get_setting("admin_password_hash"):
        return RedirectResponse(url="/setup", status_code=303)
    if not request.session.get("authenticated"):
        return RedirectResponse(url="/login", status_code=303)
    check_for_updates(request.app.state.config)
    return RedirectResponse(url="/updates", status_code=303)


@router.post("/install")
def queue_update_install(request: Request) -> RedirectResponse:
    if not request.app.state.db.get_setting("admin_password_hash"):
        return RedirectResponse(url="/setup", status_code=303)
    if not request.session.get("authenticated"):
        return RedirectResponse(url="/login", status_code=303)
    request_install(request.app.state.config)
    return RedirectResponse(url="/updates", status_code=303)


@router.post("/dismiss")
def dismiss_update(
    request: Request,
    commit: str = Form(""),
) -> RedirectResponse:
    if not request.app.state.db.get_setting("admin_password_hash"):
        return RedirectResponse(url="/setup", status_code=303)
    if not request.session.get("authenticated"):
        return RedirectResponse(url="/login", status_code=303)
    dismiss_update_prompt(request.app.state.config, commit or None)
    referer = request.headers.get("referer", "/")
    safe_target = "/"
    if referer:
        from urllib.parse import urlparse
        parsed = urlparse(referer)
        if parsed.path.startswith("/") and not parsed.path.startswith("//"):
            safe_target = parsed.path
    return RedirectResponse(url=safe_target, status_code=303)


@router.post("/toggle-auto")
def toggle_auto_update_check(
    request: Request,
    auto_update_check_enabled: str | None = Form(None),
) -> RedirectResponse:
    if not request.app.state.db.get_setting("admin_password_hash"):
        return RedirectResponse(url="/setup", status_code=303)
    if not request.session.get("authenticated"):
        return RedirectResponse(url="/login", status_code=303)
    request.app.state.db.set_setting(
        "auto_update_check_enabled",
        auto_update_check_enabled == "on",
    )
    return RedirectResponse(url="/updates", status_code=303)
