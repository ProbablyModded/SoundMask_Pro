from __future__ import annotations

from contextlib import nullcontext
import json
import logging
import shlex
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock, Thread
from typing import Any

try:
    import serial
    from serial.tools import list_ports
except ImportError:  # pragma: no cover - exercised indirectly when dependency missing
    serial = None
    list_ports = None


logger = logging.getLogger(__name__)


LIGHT_EFFECT_CHOICES: list[tuple[str, str]] = [
    ("off", "Off"),
    ("solid", "Solid"),
    ("pulse", "Pulse"),
    ("rainbow", "Rainbow"),
]
LIGHT_SCENES: list[tuple[str, str]] = [
    ("session", "In Session"),
    ("manual", "Manual Play"),
    ("muted", "Muted Session"),
    ("idle", "Idle"),
    ("error", "Error"),
]

LIGHT_DEFAULT_SETTINGS: dict[str, Any] = {
    "lights_enabled": False,
    "lights_serial_port": "auto",
    "lights_baud_rate": 115200,
    "lights_led_count": 30,
    "lights_brightness_percent": 60,
    "lights_transition_ms": 700,
    "lights_session_color": "#2d9bf0",
    "lights_session_effect": "solid",
    "lights_manual_color": "#18a957",
    "lights_manual_effect": "solid",
    "lights_muted_color": "#f5b942",
    "lights_muted_effect": "pulse",
    "lights_idle_color": "#000000",
    "lights_idle_effect": "off",
    "lights_error_color": "#d94f45",
    "lights_error_effect": "pulse",
}


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_light_port(raw_value: Any) -> str:
    value = str(raw_value or "auto").strip()
    return value or "auto"


def normalize_light_effect(raw_value: Any, default: str = "solid") -> str:
    value = str(raw_value or default).strip().lower()
    valid_values = {item[0] for item in LIGHT_EFFECT_CHOICES}
    return value if value in valid_values else default


def normalize_light_color(raw_value: Any, default: str = "#000000") -> str:
    value = str(raw_value or default).strip().upper()
    if not value:
        return default
    if not value.startswith("#"):
        value = f"#{value}"
    if len(value) != 7:
        return default
    try:
        int(value[1:], 16)
    except ValueError:
        return default
    return value


def normalize_light_int(
    raw_value: Any,
    *,
    minimum: int,
    maximum: int,
    default: int,
) -> int:
    try:
        value = int(raw_value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, value))


def normalize_light_settings(settings: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(LIGHT_DEFAULT_SETTINGS)
    normalized.update(settings)
    normalized["lights_enabled"] = bool(normalized.get("lights_enabled", False))
    normalized["lights_serial_port"] = normalize_light_port(
        normalized.get("lights_serial_port", "auto")
    )
    normalized["lights_baud_rate"] = normalize_light_int(
        normalized.get("lights_baud_rate"),
        minimum=9600,
        maximum=921600,
        default=int(LIGHT_DEFAULT_SETTINGS["lights_baud_rate"]),
    )
    normalized["lights_led_count"] = normalize_light_int(
        normalized.get("lights_led_count"),
        minimum=1,
        maximum=300,
        default=int(LIGHT_DEFAULT_SETTINGS["lights_led_count"]),
    )
    normalized["lights_brightness_percent"] = normalize_light_int(
        normalized.get("lights_brightness_percent"),
        minimum=0,
        maximum=100,
        default=int(LIGHT_DEFAULT_SETTINGS["lights_brightness_percent"]),
    )
    normalized["lights_transition_ms"] = normalize_light_int(
        normalized.get("lights_transition_ms"),
        minimum=100,
        maximum=5000,
        default=int(LIGHT_DEFAULT_SETTINGS["lights_transition_ms"]),
    )
    for scene_key, _label in LIGHT_SCENES:
        normalized[f"lights_{scene_key}_color"] = normalize_light_color(
            normalized.get(f"lights_{scene_key}_color"),
            default=str(LIGHT_DEFAULT_SETTINGS[f"lights_{scene_key}_color"]),
        )
        normalized[f"lights_{scene_key}_effect"] = normalize_light_effect(
            normalized.get(f"lights_{scene_key}_effect"),
            default=str(LIGHT_DEFAULT_SETTINGS[f"lights_{scene_key}_effect"]),
        )
    return normalized


def build_light_scene_payload(
    settings: dict[str, Any],
    scene_key: str,
) -> dict[str, Any]:
    normalized = normalize_light_settings(settings)
    if scene_key == "off":
        return {
            "command": "scene",
            "scene": "off",
            "power": False,
            "effect": "off",
            "color": "#000000",
            "brightness": 0,
            "led_count": normalized["lights_led_count"],
            "transition_ms": normalized["lights_transition_ms"],
        }
    return {
        "command": "scene",
        "scene": scene_key,
        "power": normalized["lights_enabled"],
        "effect": normalized[f"lights_{scene_key}_effect"],
        "color": normalized[f"lights_{scene_key}_color"],
        "brightness": normalized["lights_brightness_percent"],
        "led_count": normalized["lights_led_count"],
        "transition_ms": normalized["lights_transition_ms"],
    }


def resolve_runtime_light_scene(
    *,
    lights_enabled: bool,
    audio_error: bool,
    muted: bool,
    manual_active: bool,
    session_active: bool,
) -> str:
    if not lights_enabled:
        return "off"
    if audio_error:
        return "error"
    if muted:
        return "muted"
    if manual_active and session_active:
        return "manual"
    if session_active:
        return "session"
    return "idle"


class LightController:
    def __init__(self) -> None:
        self._lock = RLock()
        self._last_error: str | None = None
        self._last_message: str = "Lights have not been updated yet."
        self._last_command_at: str | None = None
        self._last_scene: str | None = None
        self._last_payload: dict[str, Any] | None = None
        self._last_port: str | None = None

    def serial_supported(self) -> bool:
        return serial is not None and list_ports is not None

    def available_ports(self) -> list[dict[str, str | int | None]]:
        if not self.serial_supported():
            return []
        ports: list[dict[str, str | int | None]] = []
        for item in list_ports.comports():
            description = item.description or "USB serial device"
            label = f"{item.device} — {description}" if description != item.device else item.device
            ports.append(
                {
                    "device": item.device,
                    "label": label,
                    "description": description,
                    "manufacturer": getattr(item, "manufacturer", None),
                    "vid": getattr(item, "vid", None),
                    "pid": getattr(item, "pid", None),
                }
            )
        return sorted(ports, key=lambda item: str(item["device"]))

    def status(self, settings: dict[str, Any]) -> dict[str, Any]:
        normalized = normalize_light_settings(settings)
        ports = self.available_ports()
        return {
            "serial_supported": self.serial_supported(),
            "available_ports": ports,
            "configured_port": normalized["lights_serial_port"],
            "resolved_port": self._resolve_port(normalized, ports),
            "last_error": self._last_error,
            "last_message": self._last_message,
            "last_command_at": self._last_command_at,
            "last_scene": self._last_scene,
        }

    def preview_scene(self, settings: dict[str, Any], scene_key: str) -> dict[str, Any]:
        normalized = normalize_light_settings(settings)
        if scene_key == "off":
            return self.turn_off(normalized, force=True)
        normalized["lights_enabled"] = True
        return self._send_scene(normalized, scene_key, force=True)

    def sync_runtime_state(self, settings: dict[str, Any], scene_key: str) -> dict[str, Any]:
        normalized = normalize_light_settings(settings)
        if scene_key == "off":
            return self.turn_off(normalized)
        return self._send_scene(normalized, scene_key, force=False)

    def turn_off(self, settings: dict[str, Any], force: bool = False) -> dict[str, Any]:
        normalized = normalize_light_settings(settings)
        return self._send_payload(
            normalized,
            build_light_scene_payload(normalized, "off"),
            scene_key="off",
            force=force,
        )

    def _send_scene(
        self,
        settings: dict[str, Any],
        scene_key: str,
        *,
        force: bool,
    ) -> dict[str, Any]:
        return self._send_payload(
            settings,
            build_light_scene_payload(settings, scene_key),
            scene_key=scene_key,
            force=force,
        )

    def _send_payload(
        self,
        settings: dict[str, Any],
        payload: dict[str, Any],
        *,
        scene_key: str,
        force: bool = False,
    ) -> dict[str, Any]:
        with self._lock:
            if not self.serial_supported():
                self._last_error = "Install pyserial to enable USB light control."
                self._last_message = self._last_error
                return {"ok": False, "message": self._last_error}

            ports = self.available_ports()
            resolved_port = self._resolve_port(settings, ports)
            if not resolved_port:
                self._last_error = (
                    "No compatible USB serial light controller was detected. "
                    "Choose a port manually or connect the ESP32-C3."
                )
                self._last_message = self._last_error
                return {"ok": False, "message": self._last_error}

            if (
                not force
                and self._last_port == resolved_port
                and self._last_payload == payload
            ):
                return {"ok": True, "message": self._last_message}

            baud_rate = int(settings["lights_baud_rate"])
            try:
                with serial.Serial(
                    resolved_port,
                    baudrate=baud_rate,
                    timeout=1,
                    write_timeout=1,
                ) as handle:
                    handle.write((json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8"))
                    handle.flush()
            except Exception as exc:  # pragma: no cover - exercised via runtime integration
                self._last_error = str(exc)
                self._last_message = (
                    f"Light controller update failed on {resolved_port}: {exc}"
                )
                logger.warning(self._last_message, exc_info=True)
                return {"ok": False, "message": self._last_message}

            self._last_port = resolved_port
            self._last_payload = payload
            self._last_scene = scene_key
            self._last_error = None
            self._last_command_at = utcnow_iso()
            self._last_message = (
                f"Sent the {scene_key} light scene to {resolved_port} at {baud_rate} baud."
            )
            return {"ok": True, "message": self._last_message}

    def _resolve_port(
        self,
        settings: dict[str, Any],
        ports: list[dict[str, str | int | None]],
    ) -> str | None:
        configured = normalize_light_port(settings.get("lights_serial_port", "auto"))
        if configured != "auto":
            return configured
        if not ports:
            return None

        def score_port(item: dict[str, str | int | None]) -> int:
            combined = " ".join(
                str(item.get(key) or "").lower()
                for key in ("device", "label", "description", "manufacturer")
            )
            if "esp32" in combined or "espressif" in combined:
                return 100
            if "jtag" in combined or "serial" in combined:
                return 75
            if "cp210" in combined or "ch340" in combined or "usb" in combined:
                return 50
            return 10

        preferred = sorted(ports, key=score_port, reverse=True)
        return str(preferred[0]["device"])


def _default_sketch_dir() -> Path:
    relative = Path("firmware") / "esp32_c3_light_controller"
    candidates = [
        Path(__file__).resolve().parents[1] / relative,
        Path(sys.prefix).parent / relative,
        Path.cwd() / relative,
        Path("/opt/SoundMask") / relative,
    ]
    for candidate in candidates:
        if (candidate / "esp32_c3_light_controller.ino").is_file():
            return candidate
    return candidates[0]


class LightFirmwareManager:
    def __init__(
        self,
        *,
        sketch_dir: Path | None = None,
        data_dir: Path | None = None,
        fqbn: str = "esp32:esp32:esp32c3:CDCOnBoot=cdc",
    ) -> None:
        self._explicit_sketch_dir = sketch_dir is not None
        self.sketch_dir = sketch_dir or _default_sketch_dir()
        self.data_dir = Path(data_dir) if data_dir is not None else None
        self.fqbn = fqbn
        self._lock = RLock()
        self._installing = False
        self._last_message = "Firmware has not been flashed from SoundMask yet."
        self._last_error: str | None = None
        self._last_action_at: str | None = None
        self._last_port: str | None = None
        self._last_log: str = ""

    def _find_cli(self) -> str | None:
        found = shutil.which("arduino-cli")
        if found:
            return found
        candidates: list[Path] = []
        if self.data_dir is not None:
            candidates.append(self.data_dir / "bin" / "arduino-cli")
        candidates.extend(
            [
                Path("/usr/local/bin/arduino-cli"),
                Path("/opt/homebrew/bin/arduino-cli"),
                Path.home() / ".local" / "bin" / "arduino-cli",
            ]
        )
        for candidate in candidates:
            if candidate.is_file() and candidate.stat().st_mode & 0o111:
                return str(candidate)
        return None

    def _build_env(self) -> dict[str, str]:
        import os

        env = dict(os.environ)
        if self.data_dir is not None:
            arduino_data = self.data_dir / ".arduino15"
            arduino_user = self.data_dir / "Arduino"
            arduino_bin = self.data_dir / "bin"
            env["HOME"] = str(self.data_dir)
            env["ARDUINO_DIRECTORIES_DATA"] = str(arduino_data)
            env["ARDUINO_DIRECTORIES_DOWNLOADS"] = str(arduino_data / "staging")
            env["ARDUINO_DIRECTORIES_USER"] = str(arduino_user)
            env["PATH"] = f"{arduino_bin}:{env.get('PATH', '')}"
        return env

    def status(
        self,
        settings: dict[str, Any],
        controller: LightController,
    ) -> dict[str, Any]:
        ports = controller.available_ports()
        resolved_port = controller._resolve_port(settings, ports)
        cli_path = self._find_cli()
        if not self._explicit_sketch_dir and not self.sketch_dir.exists():
            self.sketch_dir = _default_sketch_dir()
        return {
            "cli_available": bool(cli_path),
            "cli_path": cli_path,
            "installing": self._installing,
            "fqbn": self.fqbn,
            "sketch_dir": str(self.sketch_dir),
            "resolved_port": resolved_port,
            "last_message": self._last_message,
            "last_error": self._last_error,
            "last_action_at": self._last_action_at,
            "last_port": self._last_port,
            "last_log": self._last_log,
        }

    def install_toolchain_async(self) -> dict[str, Any]:
        with self._lock:
            if self._installing:
                return {
                    "ok": True,
                    "message": "Flashing tools are already installing in the background. Refresh in a moment to check progress.",
                }
            self._installing = True
            self._last_error = None
            self._last_message = (
                "Installing arduino-cli, ESP32-C3 core, and LED libraries in the background (takes ~2–5 minutes)..."
            )
            self._last_log = ""
            thread = Thread(
                target=self._run_install_worker,
                name="soundmask-esp32-tools-install",
                daemon=True,
            )
            thread.start()
            return {"ok": True, "message": self._last_message}

    def _run_install_worker(self) -> None:
        try:
            self.install_toolchain()
        finally:
            with self._lock:
                self._installing = False

    def install_toolchain(self) -> dict[str, Any]:
        logs: list[str] = []
        cli_path = self._find_cli()
        if not cli_path:
            bin_dir = (
                self.data_dir / "bin"
                if self.data_dir is not None
                else Path.home() / ".local" / "bin"
            )
            bin_dir.mkdir(parents=True, exist_ok=True)
            installer_cmd = [
                "sh",
                "-c",
                f"curl -fsSL https://raw.githubusercontent.com/arduino/arduino-cli/master/install.sh | BINDIR={shlex.quote(str(bin_dir))} sh",
            ]
            install_res = self._run(installer_cmd)
            if install_res.output:
                logs.append(install_res.output)
            if install_res.returncode != 0:
                self._remember_failure(
                    "Could not download arduino-cli. Check internet access or install it manually.",
                    log_output="\n\n".join(logs),
                )
                return {"ok": False, "message": self._last_message}
            cli_path = self._find_cli()
            if not cli_path:
                self._remember_failure(
                    f"arduino-cli download finished, but the binary was not found in {bin_dir}.",
                    log_output="\n\n".join(logs),
                )
                return {"ok": False, "message": self._last_message}

        steps = [
            ("Updating Arduino board index...", [cli_path, "core", "update-index"]),
            ("Installing ESP32 board core (this may take a few minutes)...", [cli_path, "core", "install", "esp32:esp32"]),
            (
                "Installing Adafruit NeoPixel & ArduinoJson libraries...",
                [cli_path, "lib", "install", "Adafruit NeoPixel", "ArduinoJson@6.21.5"],
            ),
        ]
        for label, cmd in steps:
            with self._lock:
                self._last_message = label
            res = self._run(cmd)
            if res.output:
                logs.append(res.output)
            if res.returncode != 0:
                self._remember_failure(
                    f"Setup step failed: {label}",
                    log_output="\n\n".join(logs),
                )
                return {"ok": False, "message": self._last_message}

        with self._lock:
            self._last_error = None
            self._last_action_at = utcnow_iso()
            self._last_log = "\n\n".join(logs)
            self._last_message = (
                "Flashing tools installed (arduino-cli, esp32:esp32, Adafruit NeoPixel, ArduinoJson). You can now click Flash ESP32-C3."
            )
        return {"ok": True, "message": self._last_message}

    def flash(
        self,
        settings: dict[str, Any],
        controller: LightController,
    ) -> dict[str, Any]:
        with self._lock:
            if self._installing:
                return {
                    "ok": False,
                    "message": "Wait for flashing tools installation to finish before flashing.",
                }
            cli_path = self._find_cli()
            if not cli_path:
                self._remember_failure(
                    "arduino-cli is not installed yet. Click 'Install Flashing Tools' below (or run install-pi.sh --esp32-only on a Pi)."
                )
                return {"ok": False, "message": self._last_message}

            if not self._explicit_sketch_dir and not self.sketch_dir.exists():
                self.sketch_dir = _default_sketch_dir()
            if not self.sketch_dir.exists():
                self._remember_failure(
                    f"Firmware sketch folder was not found at {self.sketch_dir}."
                )
                return {"ok": False, "message": self._last_message}

            ports = controller.available_ports()
            resolved_port = controller._resolve_port(settings, ports)
            if not resolved_port:
                self._remember_failure(
                    "No ESP32-C3 serial port was detected. Connect the controller or choose a port manually first."
                )
                return {"ok": False, "message": self._last_message}

            compile_command = [
                cli_path,
                "compile",
                "--fqbn",
                self.fqbn,
                str(self.sketch_dir),
            ]
            upload_command = [
                cli_path,
                "upload",
                "-p",
                resolved_port,
                "--fqbn",
                self.fqbn,
                str(self.sketch_dir),
            ]

            logger.info("Starting ESP32-C3 compile (%s) for %s.", self.fqbn, resolved_port)
            compile_result = self._run(compile_command)
            if compile_result.returncode != 0:
                logger.warning("ESP32-C3 compile failed:\n%s", compile_result.output)
                self._remember_failure(
                    "ESP32-C3 compile failed. Click 'Install Flashing Tools' below to install/repair the ESP32 core and libraries.",
                    log_output=compile_result.output,
                )
                return {"ok": False, "message": self._last_message}

            controller_lock = getattr(controller, "_lock", None) or nullcontext()
            logger.info("Uploading ESP32-C3 firmware to %s.", resolved_port)
            with controller_lock:
                upload_result = self._run(upload_command)
            if upload_result.returncode != 0:
                logger.warning("ESP32-C3 upload failed on %s:\n%s", resolved_port, upload_result.output)
                self._remember_failure(
                    f"ESP32-C3 upload failed on {resolved_port}. Hold BOOT, tap RST, release BOOT, and try again.",
                    log_output="\n\n".join(
                        part
                        for part in [compile_result.output, upload_result.output]
                        if part
                    ),
                )
                return {"ok": False, "message": self._last_message}

            if hasattr(controller, "_last_payload"):
                controller._last_payload = None
            logger.info("ESP32-C3 firmware flashed successfully on %s.", resolved_port)

            self._last_port = resolved_port
            self._last_error = None
            self._last_action_at = utcnow_iso()
            self._last_log = "\n\n".join(
                part
                for part in [compile_result.output, upload_result.output]
                if part
            )
            self._last_message = (
                f"ESP32-C3 firmware was compiled and flashed successfully on {resolved_port}."
            )
            return {"ok": True, "message": self._last_message}

    def _run(self, command: list[str]) -> "_CommandResult":
        kwargs: dict[str, Any] = {
            "check": False,
            "capture_output": True,
            "text": True,
        }
        if self.data_dir is not None:
            kwargs["env"] = self._build_env()
        completed = subprocess.run(command, **kwargs)
        output = "\n".join(
            part.strip()
            for part in [completed.stdout, completed.stderr]
            if part and part.strip()
        ).strip()
        return _CommandResult(returncode=completed.returncode, output=output)

    def _remember_failure(self, message: str, log_output: str = "") -> None:
        self._last_error = message
        self._last_message = message
        self._last_action_at = utcnow_iso()
        self._last_log = log_output


class _CommandResult:
    def __init__(self, *, returncode: int, output: str) -> None:
        self.returncode = returncode
        self.output = output
