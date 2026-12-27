from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from app.lights import build_light_scene_payload, normalize_light_settings, resolve_runtime_light_scene
from app.lights import LightFirmwareManager


def test_build_light_scene_payload_uses_scene_specific_settings() -> None:
    settings = normalize_light_settings(
        {
            "lights_enabled": True,
            "lights_led_count": 42,
            "lights_brightness_percent": 77,
            "lights_transition_ms": 1200,
            "lights_session_color": "#112233",
            "lights_session_effect": "pulse",
        }
    )

    payload = build_light_scene_payload(settings, "session")

    assert payload == {
        "command": "scene",
        "scene": "session",
        "power": True,
        "effect": "pulse",
        "color": "#112233",
        "brightness": 77,
        "led_count": 42,
        "transition_ms": 1200,
    }


def test_build_light_scene_payload_turns_off_when_requested() -> None:
    payload = build_light_scene_payload(normalize_light_settings({}), "off")

    assert payload["power"] is False
    assert payload["effect"] == "off"
    assert payload["color"] == "#000000"


def test_resolve_runtime_light_scene_prefers_error_then_muted_then_manual() -> None:
    assert resolve_runtime_light_scene(
        lights_enabled=True,
        audio_error=True,
        muted=True,
        manual_active=True,
        session_active=True,
    ) == "error"
    assert resolve_runtime_light_scene(
        lights_enabled=True,
        audio_error=False,
        muted=True,
        manual_active=True,
        session_active=True,
    ) == "muted"
    assert resolve_runtime_light_scene(
        lights_enabled=True,
        audio_error=False,
        muted=False,
        manual_active=True,
        session_active=True,
    ) == "manual"
    assert resolve_runtime_light_scene(
        lights_enabled=True,
        audio_error=False,
        muted=False,
        manual_active=False,
        session_active=True,
    ) == "session"
    assert resolve_runtime_light_scene(
        lights_enabled=True,
        audio_error=False,
        muted=False,
        manual_active=False,
        session_active=False,
    ) == "idle"
    assert resolve_runtime_light_scene(
        lights_enabled=False,
        audio_error=False,
        muted=False,
        manual_active=False,
        session_active=True,
    ) == "off"


class _FakeLightController:
    def __init__(self, port: str | None = "/dev/ttyUSB0") -> None:
        self.port = port

    def available_ports(self):
        if not self.port:
            return []
        return [{"device": self.port, "label": self.port}]

    def _resolve_port(self, settings, ports):
        if not ports:
            return None
        return self.port


def test_light_firmware_manager_requires_arduino_cli(monkeypatch) -> None:
    manager = LightFirmwareManager()
    controller = _FakeLightController()

    monkeypatch.setattr("app.lights.shutil.which", lambda name: None)

    result = manager.flash(normalize_light_settings({}), controller)

    assert result["ok"] is False
    assert "arduino-cli" in str(result["message"])


def test_light_firmware_manager_compiles_and_uploads(monkeypatch) -> None:
    with TemporaryDirectory() as temp_dir:
        sketch_dir = Path(temp_dir) / "esp32_c3_light_controller"
        sketch_dir.mkdir(parents=True, exist_ok=True)
        (sketch_dir / "esp32_c3_light_controller.ino").write_text("// demo", encoding="utf-8")
        manager = LightFirmwareManager(sketch_dir=sketch_dir)
        controller = _FakeLightController("/dev/ttyACM0")
        commands: list[list[str]] = []

        monkeypatch.setattr(
            "app.lights.shutil.which",
            lambda name: "/usr/local/bin/arduino-cli",
        )

        def fake_run(command, check, capture_output, text):
            commands.append(command)
            return SimpleNamespace(returncode=0, stdout="ok", stderr="")

        monkeypatch.setattr("app.lights.subprocess.run", fake_run)

        result = manager.flash(normalize_light_settings({}), controller)

        assert result["ok"] is True
        assert len(commands) == 2
        assert commands[0][:4] == [
            "/usr/local/bin/arduino-cli",
            "compile",
            "--fqbn",
            "esp32:esp32:esp32c3:CDCOnBoot=cdc",
        ]
        assert commands[1][:6] == [
            "/usr/local/bin/arduino-cli",
            "upload",
            "-p",
            "/dev/ttyACM0",
            "--fqbn",
            "esp32:esp32:esp32c3:CDCOnBoot=cdc",
        ]


def test_light_firmware_manager_installs_toolchain_into_data_dir(monkeypatch) -> None:
    with TemporaryDirectory() as temp_dir:
        data_dir = Path(temp_dir)
        manager = LightFirmwareManager(data_dir=data_dir)
        commands: list[list[str]] = []
        envs: list[dict[str, str]] = []

        monkeypatch.setattr("app.lights.shutil.which", lambda name: None)

        def fake_run(command, check=False, capture_output=True, text=True, env=None):
            commands.append(command)
            envs.append(env or {})
            if command[0] == "sh":
                cli_bin = data_dir / "bin" / "arduino-cli"
                cli_bin.parent.mkdir(parents=True, exist_ok=True)
                cli_bin.write_text("#!/bin/sh\n", encoding="utf-8")
                cli_bin.chmod(0o755)
            return SimpleNamespace(returncode=0, stdout="ok", stderr="")

        monkeypatch.setattr("app.lights.subprocess.run", fake_run)

        result = manager.install_toolchain()

        assert result["ok"] is True
        assert len(commands) == 4
        assert commands[1][1:] == ["core", "update-index"]
        assert commands[2][1:] == ["core", "install", "esp32:esp32"]
        assert commands[3][1:] == ["lib", "install", "Adafruit NeoPixel", "ArduinoJson@6.21.5"]
        assert envs[1]["ARDUINO_DIRECTORIES_DATA"] == str(data_dir / ".arduino15")
        assert envs[1]["ARDUINO_DIRECTORIES_USER"] == str(data_dir / "Arduino")
        assert manager._find_cli() == str(data_dir / "bin" / "arduino-cli")


def test_default_sketch_dir_finds_install_root_via_venv_prefix(monkeypatch) -> None:
    from app.lights import _default_sketch_dir

    with TemporaryDirectory() as temp_dir:
        install_root = Path(temp_dir) / "SoundMask"
        fake_venv = install_root / ".venv"
        sketch_dir = install_root / "firmware" / "esp32_c3_light_controller"
        sketch_dir.mkdir(parents=True, exist_ok=True)
        (sketch_dir / "esp32_c3_light_controller.ino").write_text("// ok", encoding="utf-8")

        fake_lights_py = fake_venv / "lib" / "python3.13" / "site-packages" / "app" / "lights.py"
        fake_lights_py.parent.mkdir(parents=True, exist_ok=True)
        fake_lights_py.write_text("", encoding="utf-8")

        monkeypatch.setattr("app.lights.__file__", str(fake_lights_py))
        monkeypatch.setattr("app.lights.sys.prefix", str(fake_venv))
        monkeypatch.chdir(temp_dir)

        assert _default_sketch_dir() == sketch_dir
