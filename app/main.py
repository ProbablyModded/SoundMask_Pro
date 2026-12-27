from __future__ import annotations

import hashlib
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from app import __version__
from app.audio import AudioManager
from app.audio_profiles import AudioProfileStore
from app.auth import has_admin_password, hash_password, verify_password
from app.bundled_sounds import sync_bundled_sounds
from app.calendar_client import GoogleCalendarClient, IcsCalendarClient
from app.config import ensure_app_dirs, get_config
from app.db import init_db
from app.display import (
    format_date_label,
    format_datetime_label,
    format_time_label,
)
from app.logging_setup import configure_logging
from app.lights import LightController, LightFirmwareManager
from app.routes import (
    api_router,
    calendar_router,
    calendar_view_router,
    dashboard_router,
    lights_router,
    logs_router,
    settings_router,
    sounds_router,
    studio_tools_router,
    updates_router,
    welcome_router,
)
from app.scheduler import SoundMaskScheduler
from app.sound_mixer import SoundMixManager


def _compute_asset_version(static_dir: Path) -> str:
    digest = hashlib.sha256()
    for name in ("style.css", "app.js"):
        asset_path = static_dir / name
        if asset_path.is_file():
            digest.update(asset_path.read_bytes())
    return digest.hexdigest()[:10]


APP_DIR = Path(__file__).resolve().parent
config = get_config()
ensure_app_dirs(config)
configure_logging(config)
templates = Jinja2Templates(directory=str(APP_DIR / "templates"))
templates.env.globals["app_version"] = __version__
templates.env.globals["asset_version"] = _compute_asset_version(APP_DIR / "static")
templates.env.filters["date_label"] = format_date_label
templates.env.filters["datetime_label"] = format_datetime_label
templates.env.filters["time_label"] = format_time_label
database = init_db(config)
sync_bundled_sounds(config, database)
audio = AudioManager(config.paths.logs / "mpv.sock")
audio.set_output_device(database.get_setting("audio_output_device", "auto"))
calendar_client = GoogleCalendarClient(config)
ics_calendar_client = IcsCalendarClient(config)
audio_profiles = AudioProfileStore(custom_root=config.paths.root / "profiles")
sound_mixer = SoundMixManager(
    config.paths.root / "mixes",
    audio_profile_store=audio_profiles,
)
light_controller = LightController()
light_firmware = LightFirmwareManager(data_dir=config.paths.root)
scheduler = SoundMaskScheduler(
    database,
    audio,
    calendar_client,
    ics_calendar_client,
    sound_mixer,
    light_controller,
    config=config,
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI):
    logger.info("SoundMask starting up.")
    scheduler.start()
    yield
    logger.info("SoundMask shutting down.")
    scheduler.shutdown()


app = FastAPI(title="SoundMask", lifespan=lifespan)
app.add_middleware(
    SessionMiddleware,
    secret_key=config.session_secret,
    https_only=False,
    same_site="lax",
    max_age=60 * 60 * 8,
)
app.mount("/static", StaticFiles(directory=str(APP_DIR / "static")), name="static")

app.state.templates = templates
app.state.db = database
app.state.scheduler = scheduler
app.state.config = config
app.state.audio = audio
app.state.calendar_client = calendar_client
app.state.ics_calendar_client = ics_calendar_client
app.state.audio_profiles = audio_profiles
app.state.sound_mixer = sound_mixer
app.state.light_controller = light_controller
app.state.light_firmware = light_firmware

app.include_router(dashboard_router)
app.include_router(welcome_router)
app.include_router(api_router)
app.include_router(studio_tools_router)
app.include_router(calendar_view_router)
app.include_router(lights_router)
app.include_router(logs_router)
app.include_router(settings_router)
app.include_router(sounds_router)
app.include_router(calendar_router)
app.include_router(updates_router)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/setup", response_class=HTMLResponse)
async def setup_page(request: Request) -> Response:
    if has_admin_password(request.app.state.db):
        return RedirectResponse(url="/login", status_code=303)
    return templates.TemplateResponse(
        request,
        "login.html",
        {"setup_mode": True, "error": None},
    )


@app.post("/setup", response_class=HTMLResponse)
async def setup_password(
    request: Request,
    password: str = Form(...),
    password_confirm: str = Form(...),
) -> Response:
    if has_admin_password(request.app.state.db):
        return RedirectResponse(url="/login", status_code=303)
    if password != password_confirm:
        return templates.TemplateResponse(
            request,
            "login.html",
            {"setup_mode": True, "error": "Passwords did not match."},
            status_code=400,
        )
    request.app.state.db.set_setting(
        "admin_password_hash",
        hash_password(password),
    )
    request.session["authenticated"] = True
    return RedirectResponse(url="/welcome", status_code=303)


@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request) -> Response:
    if not has_admin_password(request.app.state.db):
        return RedirectResponse(url="/setup", status_code=303)
    return templates.TemplateResponse(
        request,
        "login.html",
        {"setup_mode": False, "error": None},
    )


@app.post("/login", response_class=HTMLResponse)
async def login(
    request: Request,
    password: str = Form(...),
) -> Response:
    db = request.app.state.db
    password_hash = db.get_setting("admin_password_hash")
    if not password_hash or not verify_password(password, password_hash):
        return templates.TemplateResponse(
            request,
            "login.html",
            {"setup_mode": False, "error": "Invalid password."},
            status_code=400,
        )
    request.session["authenticated"] = True
    return RedirectResponse(url="/", status_code=303)


@app.post("/logout")
async def logout(request: Request) -> RedirectResponse:
    request.session.clear()
    return RedirectResponse(url="/login", status_code=303)
