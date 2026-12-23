from __future__ import annotations

import asyncio
import importlib
import sys
from dataclasses import dataclass
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import urlencode

import pytest

import app.bundled_sounds as bundled_sounds_mod
from app.config import AppConfig, AppPaths
from app.db import init_db


@dataclass
class _Response:
    status_code: int
    headers: dict[str, str]
    body: bytes

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")


class _AsgiClient:
    """Minimal zero-dependency ASGI client with cookie tracking for tests."""

    def __init__(self, asgi_app) -> None:
        self.app = asgi_app
        self.cookies: dict[str, str] = {}

    def request(
        self,
        method: str,
        path: str,
        data: dict[str, str] | None = None,
    ) -> _Response:
        return asyncio.run(self._request_async(method, path, data))

    def get(self, path: str) -> _Response:
        return self.request("GET", path)

    def post(self, path: str, data: dict[str, str] | None = None) -> _Response:
        return self.request("POST", path, data=data)

    async def _request_async(
        self,
        method: str,
        path: str,
        data: dict[str, str] | None = None,
    ) -> _Response:
        headers: list[tuple[bytes, bytes]] = [(b"host", b"testserver")]
        if self.cookies:
            cookie_val = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
            headers.append((b"cookie", cookie_val.encode("latin-1")))
        body = b""
        if data is not None:
            body = urlencode(data).encode("utf-8")
            headers.append((b"content-type", b"application/x-www-form-urlencoded"))
            headers.append((b"content-length", str(len(body)).encode("latin-1")))

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": b"",
            "headers": headers,
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }

        sent = False
        status_code = 500
        resp_headers: dict[str, str] = {}
        chunks: list[bytes] = []

        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return {"type": "http.disconnect"}

        async def send(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                for raw_k, raw_v in message.get("headers", []):
                    k = raw_k.decode("latin-1").lower()
                    v = raw_v.decode("latin-1")
                    if k == "set-cookie":
                        jar = SimpleCookie()
                        jar.load(v)
                        for name, morsel in jar.items():
                            if morsel.value == "" or morsel.get("max-age") == "0":
                                self.cookies.pop(name, None)
                            else:
                                self.cookies[name] = morsel.value
                    resp_headers[k] = v
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))

        await self.app(scope, receive, send)
        return _Response(status_code=status_code, headers=resp_headers, body=b"".join(chunks))


class _StubScheduler:
    def __init__(self, db) -> None:
        self.db = db
        self.sync_calls = 0
        self.current_blocks: list[object] = []
        self.last_sync_message = "Ready"
        self.last_sync_at = None
        self.last_sync_ok = True

    def sync_cycle(self) -> None:
        self.sync_calls += 1

    def current_session_mute_until(self):
        return None

    def get_status(self):
        return {
            "state": "idle",
            "muted": False,
            "mute_until": None,
            "manual_active": False,
            "manual_play_until": None,
            "ending_soon": False,
            "active_sound": "Rain",
            "active_scene_name": "",
            "noise_gen_enabled": bool(self.db.get_setting("noise_gen_enabled", False)),
            "noise_gen_type": self.db.get_setting("noise_gen_type", "speech_shaped"),
            "volume_percent": int(self.db.get_setting("volume_percent", 60)),
            "next_block": None,
            "active_block": None,
            "last_error": None,
            "last_sync_at": None,
        }

    def get_dashboard_status(self):
        return self.get_status()

    def build_schedule_view(self):
        return {
            "timeline_hours": ["7 AM", "9 AM", "11 AM", "1 PM", "3 PM", "5 PM", "7 PM", "9 PM"],
            "now_percent": 50,
            "now_label": "1:00 PM",
            "timeline_segments": [],
            "entries": [],
        }

    def start(self) -> None:
        return None

    def shutdown(self) -> None:
        return None


def _seed_sounds(config: AppConfig, db) -> None:
    config.paths.sounds.mkdir(parents=True, exist_ok=True)
    for filename, name, category in [
        ("Rain.mp3", "Rain", "Water"),
        ("Brown Noise.mp3", "Brown Noise", "Masking Noise"),
        ("Birds.mp3", "Birds", "Nature"),
    ]:
        p = config.paths.sounds / filename
        p.write_bytes(b"ID3")
        db.add_sound(filename, name, str(p), "audio/mpeg", category=category)


@pytest.fixture(scope="module")
def loaded_main_module(tmp_path_factory):
    base_dir = tmp_path_factory.mktemp("soundmask_welcome_mod")
    orig_sync = bundled_sounds_mod.sync_bundled_sounds
    bundled_sounds_mod.sync_bundled_sounds = _seed_sounds

    env_patch = pytest.MonkeyPatch()
    env_patch.setenv("SOUNDMASK_DATA_DIR", str(base_dir))
    env_patch.setenv("SOUNDMASK_SECRET_KEY", "test-secret-key")
    env_patch.setenv("SOUNDMASK_DISABLE_BACKGROUND_SYNC", "1")
    sys.modules.pop("app.main", None)
    main_mod = importlib.import_module("app.main")
    bundled_sounds_mod.sync_bundled_sounds = orig_sync
    yield main_mod
    env_patch.undo()


def _make_client(tmp_path: Path, loaded_main_module, monkeypatch) -> tuple[_AsgiClient, object, _StubScheduler]:
    data_root = tmp_path / "data"
    paths = AppPaths(
        root=data_root,
        database=data_root / "SoundMask.sqlite",
        sounds=data_root / "sounds",
        tokens=data_root / "tokens",
        logs=data_root / "logs",
    )
    for directory in (paths.root, paths.sounds, paths.tokens, paths.logs):
        directory.mkdir(parents=True, exist_ok=True)
    cfg = AppConfig(
        env="test",
        host="127.0.0.1",
        port=8080,
        session_secret="test-secret-key",
        google_client_secret=None,
        paths=paths,
    )
    db = init_db(cfg)
    _seed_sounds(cfg, db)
    sched = _StubScheduler(db)

    monkeypatch.setattr(loaded_main_module, "database", db)
    monkeypatch.setattr(loaded_main_module.app.state, "db", db)
    monkeypatch.setattr(loaded_main_module.app.state, "scheduler", sched)
    return _AsgiClient(loaded_main_module.app), db, sched


def _setup_account(client: _AsgiClient, password: str = "correct-horse-battery") -> None:
    response = client.post(
        "/setup",
        data={"password": password, "password_confirm": password},
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/welcome"


def test_onboarding_default_and_setup_login_redirects(tmp_path: Path, loaded_main_module, monkeypatch) -> None:
    client, db, _sched = _make_client(tmp_path, loaded_main_module, monkeypatch)
    assert db.get_setting("onboarding_completed") is False

    _setup_account(client)

    welcome_resp = client.get("/welcome")
    assert welcome_resp.status_code == 200
    assert 'class="faceplate-unit wizard-mini-fp"' in welcome_resp.text
    assert "Let's make SoundMask yours." in welcome_resp.text
    assert '<select name="timezone_name">' in welcome_resp.text
    assert '<option value="America/New_York" selected>' in welcome_resp.text
    assert 'value="google"' not in welcome_resp.text
    assert "/static/style.css?v=" in welcome_resp.text
    assert "/static/app.js?v=" in welcome_resp.text

    sw_resp = client.get("/sw.js")
    assert sw_resp.status_code == 200
    assert "soundmask-shell-v2" in sw_resp.text
    assert sw_resp.headers.get("cache-control") == "no-cache"

    logout_resp = client.post("/logout")
    assert logout_resp.status_code == 303
    login_resp = client.post("/login", data={"password": "correct-horse-battery"})
    assert login_resp.status_code == 303
    assert login_resp.headers["location"] == "/"

    home_resp = client.get("/")
    assert home_resp.status_code == 200
    assert "New here? Finish setup in ~2 minutes" in home_resp.text
    assert 'class="nav-more-drawer"' in home_resp.text


def test_welcome_complete_persists_ics_and_v4_lights(tmp_path: Path, loaded_main_module, monkeypatch) -> None:
    client, db, sched = _make_client(tmp_path, loaded_main_module, monkeypatch)
    _setup_account(client)

    resp = client.post(
        "/welcome/complete",
        data={
            "space_type": "open_office",
            "timezone_name": "America/New_York",
            "active_hours_start": "08:00",
            "active_hours_end": "18:30",
            "sound_mood": "deep_privacy",
            "volume_percent": "72",
            "trigger_choice": "ics",
            "ics_url": "https://example.com/office.ics",
            "buffer_preset": "extra",
            "lights_enabled": "on",
            "lights_v4_matrix": "on",
            "led_theme_color": "#10b981",
            "led_theme_effect": "pulse",
            "end_cue_enabled": "on",
        },
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/"
    assert sched.sync_calls == 1

    settings = db.get_settings()
    assert settings["onboarding_completed"] is True
    assert settings["sound_profile_id"] == "speech_privacy"
    assert settings["calibration_target_dba"] == 50.0
    assert settings["timezone_name"] == "America/New_York"
    assert settings["active_hours_start"] == "08:00"
    assert settings["active_hours_end"] == "18:30"
    assert settings["active_hours_enabled"] is True
    assert settings["volume_percent"] == 72
    assert settings["noise_gen_enabled"] is True
    assert settings["noise_gen_type"] == "speech_shaped"
    assert settings["start_buffer_minutes"] == 5
    assert settings["end_buffer_minutes"] == 5
    assert settings["calendar_source"] == "ics"
    assert settings["trigger_mode"] == "freebusy"
    assert settings["lights_enabled"] is True
    assert settings["lights_led_count"] == 109
    assert settings["lights_baud_rate"] == 115200
    assert settings["lights_session_color"].lower() == "#10b981"
    assert settings["lights_session_effect"] == "pulse"
    assert settings["end_warning_enabled"] is True
    assert settings["end_warning_chime_enabled"] is True
    assert settings["adaptive_ramp_enabled"] is True

    feeds = db.list_ics_feeds()
    assert any(feed["location"] == "https://example.com/office.ics" for feed in feeds)

    home_resp = client.get("/")
    assert home_resp.status_code == 200
    assert "New here? Finish setup in ~2 minutes" not in home_resp.text


def test_welcome_complete_ignores_removed_google_choice(tmp_path: Path, loaded_main_module, monkeypatch) -> None:
    client, db, sched = _make_client(tmp_path, loaded_main_module, monkeypatch)
    _setup_account(client)

    resp = client.post(
        "/welcome/complete",
        data={
            "space_type": "home_study",
            "sound_mood": "pure_masking",
            "volume_percent": "45",
            "trigger_choice": "google",
            "buffer_preset": "none",
            "led_theme_color": "invalid-color",
            "led_theme_effect": "sparkles",
        },
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/"
    assert sched.sync_calls == 1

    settings = db.get_settings()
    assert settings["onboarding_completed"] is True
    assert settings["sound_profile_id"] == "night_gentle"
    assert settings["calibration_target_dba"] == 44.0
    assert settings["volume_percent"] == 45
    assert settings["noise_gen_enabled"] is True
    assert settings["noise_gen_type"] == "pink"
    assert settings["start_buffer_minutes"] == 0
    assert settings["end_buffer_minutes"] == 0
    assert settings["calendar_source"] == "ics"
    assert settings["trigger_mode"] == "fake"
    assert settings["lights_enabled"] is False
    assert settings["lights_session_color"].lower() == "#2d9bf0"
    assert settings["lights_session_effect"] == "solid"
    assert settings["end_warning_enabled"] is False
    assert settings["end_warning_chime_enabled"] is False


def test_calendar_page_hides_unconfigured_google_signin(tmp_path: Path, loaded_main_module, monkeypatch) -> None:
    client, db, _sched = _make_client(tmp_path, loaded_main_module, monkeypatch)
    _setup_account(client)
    db.set_setting("calendar_source", "google")

    cal_resp = client.get("/calendar")
    assert cal_resp.status_code == 200
    assert "/calendar/oauth/start" not in cal_resp.text
    assert "Secret address in iCal format" in cal_resp.text


def test_welcome_skip_marks_completed_and_redirects_home(tmp_path: Path, loaded_main_module, monkeypatch) -> None:
    client, db, _sched = _make_client(tmp_path, loaded_main_module, monkeypatch)
    _setup_account(client)
    skip_resp = client.post("/welcome/skip")
    assert skip_resp.status_code == 303
    assert skip_resp.headers["location"] == "/"
    assert db.get_setting("onboarding_completed") is True


def test_welcome_requires_auth(tmp_path: Path, loaded_main_module, monkeypatch) -> None:
    client, _db, _sched = _make_client(tmp_path, loaded_main_module, monkeypatch)
    assert client.get("/welcome").headers["location"] == "/setup"
    assert client.post("/welcome/skip").headers["location"] == "/setup"
    assert client.post("/welcome/complete").headers["location"] == "/setup"

    _setup_account(client)
    client.post("/logout")
    assert client.get("/welcome").headers["location"] == "/login"
    assert client.post("/welcome/skip").headers["location"] == "/login"
    assert client.post("/welcome/complete").headers["location"] == "/login"
