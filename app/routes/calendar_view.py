from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.auth import login_required
from app.schedule_views import build_calendar_view, start_of_week_sunday
from app.timezones import resolve_timezone

router = APIRouter(prefix="/calendar-view")


@router.get("", response_class=HTMLResponse)
@login_required
async def calendar_view_page(request: Request) -> HTMLResponse:
    scheduler = request.app.state.scheduler
    settings = request.app.state.db.get_settings()
    timezone_name = settings.get("timezone_name")
    local_tz = resolve_timezone(timezone_name)
    try:
        week_offset = int(request.query_params.get("week_offset", "0"))
    except ValueError:
        week_offset = 0
    week_offset = max(-26, min(26, week_offset))
    now = datetime.now(timezone.utc)
    local_now = now.astimezone(local_tz)
    week_start_local = start_of_week_sunday(local_now) + timedelta(days=week_offset * 7)
    week_end_local = week_start_local + timedelta(days=7)
    calendar_fetch_error = None
    try:
        calendar_blocks = scheduler.calendar_blocks_for_window(
            week_start_local.astimezone(timezone.utc),
            week_end_local.astimezone(timezone.utc),
        )
    except Exception as exc:
        calendar_fetch_error = str(exc)
        calendar_blocks = list(scheduler.calendar_blocks) if week_offset == 0 else []
    return request.app.state.templates.TemplateResponse(
        request,
        "calendar_view.html",
        {
            "calendar_view": build_calendar_view(
                list(calendar_blocks),
                now=now,
                days=7,
                timezone_name=timezone_name,
                start_on_week=True,
                week_offset=week_offset,
                preferred_start_hour=int(settings.get("calendar_view_start_hour", 7)),
                preferred_end_hour=int(settings.get("calendar_view_end_hour", 21)),
            ),
            "status": scheduler.get_status(),
            "week_offset": week_offset,
            "calendar_fetch_error": calendar_fetch_error,
        },
    )
