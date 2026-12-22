from __future__ import annotations

import hashlib
import hmac
import json
import logging
import socket
import struct
import threading
import urllib.error
import urllib.request
from typing import Any, Mapping

logger = logging.getLogger(__name__)


def sign_webhook_payload(body: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def send_webhook(
    url: str,
    payload: Mapping[str, Any],
    *,
    secret: str = "",
    timeout: float = 4.0,
) -> tuple[bool, str]:
    target = url.strip()
    if not target:
        return (False, "No webhook URL configured.")
    body = json.dumps(dict(payload), separators=(",", ":")).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "SoundMask/1.0",
    }
    if secret.strip():
        headers["X-SoundMask-Signature"] = sign_webhook_payload(body, secret.strip())
    req = urllib.request.Request(target, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return (200 <= resp.status < 300, f"HTTP {resp.status}")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return (False, str(exc))


def _mqtt_encode_str(text: str) -> bytes:
    raw = text.encode("utf-8")
    return struct.pack("!H", len(raw)) + raw


def _mqtt_encode_remaining_length(length: int) -> bytes:
    out = bytearray()
    while True:
        byte = length % 128
        length //= 128
        if length > 0:
            byte |= 0x80
        out.append(byte)
        if length == 0:
            break
    return bytes(out)


def build_mqtt_connect_packet(
    client_id: str,
    *,
    username: str = "",
    password: str = "",
    keepalive: int = 15,
) -> bytes:
    flags = 0x02  # Clean session
    payload = _mqtt_encode_str(client_id)
    if username:
        flags |= 0x80
        payload += _mqtt_encode_str(username)
    if password:
        flags |= 0x40
        payload += _mqtt_encode_str(password)
    variable = (
        _mqtt_encode_str("MQTT")
        + bytes([4, flags])  # Protocol level 4 = MQTT 3.1.1
        + struct.pack("!H", keepalive)
    )
    body = variable + payload
    return b"\x10" + _mqtt_encode_remaining_length(len(body)) + body


def build_mqtt_publish_packet(topic: str, payload: bytes, *, retain: bool = False) -> bytes:
    header = 0x30 | (0x01 if retain else 0x00)
    body = _mqtt_encode_str(topic) + payload
    return bytes([header]) + _mqtt_encode_remaining_length(len(body)) + body


def publish_mqtt_message(
    host: str,
    port: int,
    topic: str,
    payload: Mapping[str, Any] | str,
    *,
    username: str = "",
    password: str = "",
    retain: bool = False,
    timeout: float = 3.0,
) -> tuple[bool, str]:
    clean_host = host.strip()
    if not clean_host:
        return (False, "No MQTT broker host configured.")
    raw_payload = (
        json.dumps(dict(payload), separators=(",", ":")).encode("utf-8")
        if isinstance(payload, Mapping)
        else str(payload).encode("utf-8")
    )
    try:
        with socket.create_connection((clean_host, int(port)), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(
                build_mqtt_connect_packet(
                    "soundmask-appliance",
                    username=username.strip(),
                    password=password,
                )
            )
            connack = sock.recv(4)
            if len(connack) < 4 or connack[0] != 0x20 or connack[3] != 0x00:
                code = connack[3] if len(connack) >= 4 else -1
                return (False, f"MQTT broker rejected connection (code {code}).")
            sock.sendall(build_mqtt_publish_packet(topic, raw_payload, retain=retain))
            sock.sendall(b"\xe0\x00")  # DISCONNECT
        return (True, f"Published to {topic}")
    except (OSError, TimeoutError, ValueError) as exc:
        return (False, str(exc))


def build_ha_discovery_payloads(topic_prefix: str = "soundmask") -> dict[str, dict[str, Any]]:
    prefix = topic_prefix.strip("/ ") or "soundmask"
    device = {
        "identifiers": ["soundmask_appliance"],
        "name": "SoundMask",
        "manufacturer": "SoundMask Local",
        "model": "v4 Acoustic Privacy Appliance",
    }
    return {
        f"homeassistant/sensor/{prefix}_state/config": {
            "name": "SoundMask State",
            "unique_id": f"{prefix}_state",
            "state_topic": f"{prefix}/state",
            "value_template": "{{ value_json.state }}",
            "icon": "mdi:waveform",
            "device": device,
        },
        f"homeassistant/sensor/{prefix}_mix/config": {
            "name": "SoundMask Active Mix",
            "unique_id": f"{prefix}_mix",
            "state_topic": f"{prefix}/state",
            "value_template": "{{ value_json.active_sound }}",
            "icon": "mdi:music-box-multiple",
            "device": device,
        },
        f"homeassistant/sensor/{prefix}_volume/config": {
            "name": "SoundMask Volume",
            "unique_id": f"{prefix}_volume",
            "state_topic": f"{prefix}/state",
            "value_template": "{{ value_json.volume_percent }}",
            "unit_of_measurement": "%",
            "icon": "mdi:volume-high",
            "device": device,
        },
        f"homeassistant/binary_sensor/{prefix}_muted/config": {
            "name": "SoundMask Muted",
            "unique_id": f"{prefix}_muted",
            "state_topic": f"{prefix}/state",
            "value_template": "{{ 'ON' if value_json.muted else 'OFF' }}",
            "icon": "mdi:volume-off",
            "device": device,
        },
    }


def dispatch_state_event_async(
    settings: Mapping[str, Any],
    event_payload: Mapping[str, Any],
) -> None:
    webhook_url = str(settings.get("webhook_url") or "").strip()
    webhook_secret = str(settings.get("webhook_secret") or "")
    mqtt_enabled = bool(settings.get("mqtt_enabled", False))
    mqtt_host = str(settings.get("mqtt_host") or "").strip()
    if not webhook_url and not (mqtt_enabled and mqtt_host):
        return

    payload_copy = dict(event_payload)
    mqtt_port = int(settings.get("mqtt_port", 1883) or 1883)
    mqtt_prefix = str(settings.get("mqtt_topic_prefix") or "soundmask").strip("/ ") or "soundmask"
    mqtt_user = str(settings.get("mqtt_username") or "")
    mqtt_pass = str(settings.get("mqtt_password") or "")

    def worker() -> None:
        if webhook_url:
            ok, detail = send_webhook(webhook_url, payload_copy, secret=webhook_secret)
            if not ok:
                logger.warning("Webhook delivery failed: %s", detail)
        if mqtt_enabled and mqtt_host:
            ok, detail = publish_mqtt_message(
                mqtt_host,
                mqtt_port,
                f"{mqtt_prefix}/state",
                payload_copy,
                username=mqtt_user,
                password=mqtt_pass,
                retain=True,
            )
            if not ok:
                logger.warning("MQTT publish failed: %s", detail)

    thread = threading.Thread(target=worker, daemon=True, name="soundmask-notify")
    thread.start()
