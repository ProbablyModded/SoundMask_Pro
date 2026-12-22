from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from typing import Any, Mapping

from app.models import SoundPreset, TriggerBlock
from app.timezones import resolve_timezone
from app.trigger_rules import _within_active_hours


@dataclass(slots=True, frozen=True)
class ActiveSceneOverride:
    name: str
    source: str  # "rule" or "daypart"
    preset_id: str = ""
    led_color: str = ""
    led_effect: str = ""
    volume_override: int | None = None


@dataclass(slots=True, frozen=True)
class AdaptivePlaybackPlan:
    should_play: bool
    reason: str
    effective_volume_percent: int
    ending_soon: bool
    end_warning_key: str | None
    should_trigger_chime: bool
    led_color_override: str | None
    led_effect_override: str | None


def _parse_hhmm(raw: Any, fallback: str = "00:00") -> time:
    try:
        return time.fromisoformat(str(raw or fallback).strip())
    except ValueError:
        return time.fromisoformat(fallback)


def time_in_window(current: time, start: time, end: time) -> bool:
    if start == end:
        return True
    if start < end:
        return start <= current < end
    # Overnight window (e.g. 22:00 -> 06:00)
    return current >= start or current < end


def resolve_active_scene_override(
    now: datetime,
    settings: Mapping[str, Any],
    daypart_scenes: list[dict[str, Any]],
    rule_bindings: Mapping[str, Mapping[str, Any]],
    active_block: TriggerBlock | None,
    presets_by_id: Mapping[str, SoundPreset] | None = None,
) -> ActiveSceneOverride | None:
    if not bool(settings.get("schedule_scenes_enabled", False)):
        return None

    # 1. Active rule binding takes highest precedence.
    if active_block is not None and active_block.matched_rule_id is not None:
        binding = rule_bindings.get(str(active_block.matched_rule_id))
        if binding:
            preset_id = str(binding.get("preset_id") or "")
            preset_name = (
                presets_by_id[preset_id].name
                if presets_by_id and preset_id in presets_by_id
                else ""
            )
            return ActiveSceneOverride(
                name=preset_name or f"Rule #{active_block.matched_rule_id}",
                source="rule",
                preset_id=preset_id,
                led_color=str(binding.get("led_color") or "").upper(),
                led_effect=str(binding.get("led_effect") or "").lower(),
                volume_override=None,
            )

    # 2. Fall back to matching time-of-day daypart scene.
    local_time = (
        now.astimezone(resolve_timezone(str(settings.get("timezone_name", "system"))))
        .timetz()
        .replace(tzinfo=None)
    )
    for scene in daypart_scenes:
        start_val = _parse_hhmm(scene.get("start_time"), "00:00")
        end_val = _parse_hhmm(scene.get("end_time"), "00:00")
        if time_in_window(local_time, start_val, end_val):
            raw_vol = scene.get("volume_override")
            vol_override = None
            if raw_vol not in (None, ""):
                try:
                    vol_override = max(0, min(150, int(raw_vol)))
                except (TypeError, ValueError):
                    vol_override = None
            return ActiveSceneOverride(
                name=str(scene.get("name") or "Scheduled Scene"),
                source="daypart",
                preset_id=str(scene.get("preset_id") or ""),
                led_color=str(scene.get("led_color") or "").upper(),
                led_effect=str(scene.get("led_effect") or "").lower(),
                volume_override=vol_override,
            )

    return None


def compute_adaptive_playback(
    now: datetime,
    settings: Mapping[str, Any],
    *,
    base_should_play: bool,
    base_reason: str,
    active_block: TriggerBlock | None,
    base_volume_percent: int,
    scene_override: ActiveSceneOverride | None = None,
    last_chime_key: str | None = None,
) -> AdaptivePlaybackPlan:
    target_volume = (
        scene_override.volume_override
        if scene_override is not None and scene_override.volume_override is not None
        else int(base_volume_percent)
    )
    target_volume = max(0, min(150, target_volume))

    should_play = base_should_play
    reason = base_reason
    effective_volume = target_volume
    ending_soon = False
    end_warning_key: str | None = None
    should_trigger_chime = False
    led_color_override: str | None = (
        scene_override.led_color or None if scene_override is not None else None
    )
    led_effect_override: str | None = (
        scene_override.led_effect or None if scene_override is not None else None
    )

    # Break ambience: keep a gentle floor during active hours between sessions (unless muted)
    if (
        not should_play
        and reason == "idle"
        and bool(settings.get("break_ambience_enabled", False))
        and _within_active_hours(now, dict(settings))
    ):
        should_play = True
        reason = "break_ambience"
        break_vol = max(0, min(100, int(settings.get("break_volume_percent", 20))))
        effective_volume = min(target_volume, break_vol) if target_volume > 0 else 0

    # Gentle adaptive start ramp for scheduled sessions
    if (
        should_play
        and reason == "calendar_active"
        and active_block is not None
        and bool(settings.get("adaptive_ramp_enabled", False))
    ):
        ramp_minutes = max(1, min(30, int(settings.get("adaptive_ramp_minutes", 3))))
        elapsed_seconds = max(0.0, (now - active_block.start_time).total_seconds())
        ramp_seconds = ramp_minutes * 60.0
        if elapsed_seconds < ramp_seconds:
            progress = elapsed_seconds / ramp_seconds
            # Ease smoothly from 30% up to 100% of target volume
            multiplier = 0.30 + 0.70 * progress
            effective_volume = max(1, int(round(target_volume * multiplier)))

    # End-of-session warning cue (amber LED + optional one-shot soft chime)
    if (
        should_play
        and reason == "calendar_active"
        and active_block is not None
        and bool(settings.get("end_warning_enabled", False))
    ):
        warn_minutes = max(1, min(30, int(settings.get("end_warning_minutes", 5))))
        remaining_seconds = (active_block.end_time - now).total_seconds()
        if 0 < remaining_seconds <= warn_minutes * 60:
            ending_soon = True
            end_warning_key = active_block.end_time.isoformat()
            warn_color = str(settings.get("end_warning_led_color") or "#F59E0B").strip().upper()
            led_color_override = warn_color
            led_effect_override = "pulse"
            if (
                bool(settings.get("end_warning_chime_enabled", False))
                and last_chime_key != end_warning_key
            ):
                should_trigger_chime = True

    return AdaptivePlaybackPlan(
        should_play=should_play,
        reason=reason,
        effective_volume_percent=effective_volume,
        ending_soon=ending_soon,
        end_warning_key=end_warning_key,
        should_trigger_chime=should_trigger_chime,
        led_color_override=led_color_override,
        led_effect_override=led_effect_override,
    )
