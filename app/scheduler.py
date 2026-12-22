from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from threading import Lock
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler

from app.audio import AudioManager, DEFAULT_VOLUME_PERCENT
from app.calendar_client import GoogleCalendarClient, IcsCalendarClient
from app.db import Database, utcnow_iso
from app.integrations import dispatch_state_event_async
from app.lights import LightController, resolve_runtime_light_scene
from app.models import ManualState, ResolvedSoundMixLayer, SoundRecord, TriggerBlock
from app.noise_generator import (
    generate_calibration_wav,
    generate_noise_wav,
    generate_soft_chime_wav,
    normalize_noise_type,
)
from app.scene_automation import (
    compute_adaptive_playback,
    resolve_active_scene_override,
)
from app.sound_mixer import SoundMixManager
from app.timezones import resolve_timezone
from app.trigger_rules import (
    apply_buffers,
    get_next_block,
    is_now_in_active_block,
    merge_blocks,
    should_play,
)


logger = logging.getLogger(__name__)


class SoundMaskScheduler:
    LOOKAHEAD_HOURS = 72

    def __init__(
        self,
        db: Database,
        audio: AudioManager,
        calendar_client: GoogleCalendarClient,
        ics_calendar_client: IcsCalendarClient,
        sound_mixer: SoundMixManager,
        lights_controller: LightController | None = None,
        config: Any | None = None,
    ):
        self.db = db
        self.audio = audio
        self.calendar_client = calendar_client
        self.ics_calendar_client = ics_calendar_client
        self.sound_mixer = sound_mixer
        self.lights_controller = lights_controller
        self.config = config
        self.scheduler = BackgroundScheduler(timezone="UTC")
        self.current_blocks: list[TriggerBlock] = []
        self.calendar_blocks: list[TriggerBlock] = []
        self.last_sync_ok = False
        self.last_sync_message = "Not synced yet"
        self.last_sync_at: str | None = None
        self._lock = Lock()
        self._last_chime_key: str | None = None
        self._last_event_signature: tuple[Any, ...] | None = None
        self._active_scene_name: str = ""
        self._ending_soon: bool = False
        self._effective_volume_percent: int | None = None

    def _generated_dir(self):
        path = self.db.database_path.parent / "generated"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def ensure_noise_asset(self, noise_type: str):
        kind = normalize_noise_type(noise_type)
        out = self._generated_dir() / f"noise_{kind}.wav"
        if not out.exists():
            generate_noise_wav(out, kind, duration_seconds=12.0)
        return out

    def ensure_chime_asset(self):
        out = self._generated_dir() / "soft_chime.wav"
        if not out.exists():
            generate_soft_chime_wav(out)
        return out

    def ensure_calibration_asset(self):
        out = self._generated_dir() / "calibration_pink.wav"
        if not out.exists():
            generate_calibration_wav(out, duration_seconds=15.0)
        return out

    def _resolve_layers_with_scene_and_noise(
        self,
        settings: dict[str, Any],
        mix_layers: list[ResolvedSoundMixLayer],
        scene_preset_id: str,
        sounds_by_id: dict[int, SoundRecord],
        presets_by_id: dict[str, Any],
    ) -> list[ResolvedSoundMixLayer]:
        layers = list(mix_layers)
        if scene_preset_id and scene_preset_id in presets_by_id:
            preset = presets_by_id[scene_preset_id]
            preset_layers = [
                ResolvedSoundMixLayer(sound=sounds_by_id[l.sound_id], volume_percent=l.volume_percent)
                for l in preset.layers
                if l.sound_id in sounds_by_id
            ]
            if preset_layers:
                layers = preset_layers

        if bool(settings.get("noise_gen_enabled", False)):
            noise_type = normalize_noise_type(str(settings.get("noise_gen_type", "speech_shaped")))
            noise_vol = max(0, min(100, int(settings.get("noise_gen_volume_percent", 40))))
            if noise_vol > 0:
                noise_path = self.ensure_noise_asset(noise_type)
                noise_record = SoundRecord(
                    id=-1,
                    filename=noise_path.name,
                    display_name=f"{noise_type.replace('_', ' ').title()} Masking",
                    category="Generator",
                    path=noise_path,
                    mime_type="audio/wav",
                    created_at="",
                    is_active=False,
                )
                layers.append(ResolvedSoundMixLayer(sound=noise_record, volume_percent=noise_vol))
        return layers

    def start(self) -> None:
        if self.scheduler.running:
            return
        interval = int(self.db.get_setting("calendar_sync_interval_seconds", 60))
        self.scheduler.add_job(
            self.sync_cycle,
            "interval",
            seconds=max(15, interval),
            id="calendar_sync",
            replace_existing=True,
        )
        self.scheduler.add_job(
            self.evaluate_playback,
            "interval",
            seconds=10,
            id="playback_eval",
            replace_existing=True,
        )
        if self.config is not None:
            self.scheduler.add_job(
                self.check_updates_if_enabled,
                "interval",
                hours=12,
                id="update_check",
                replace_existing=True,
            )
        self.scheduler.start()
        self.sync_cycle()
        self.evaluate_playback()

    def check_updates_if_enabled(self) -> None:
        if self.config is None:
            return
        if not bool(self.db.get_setting("auto_update_check_enabled", True)):
            return
        try:
            from app.update_manager import check_for_updates

            check_for_updates(self.config)
        except Exception as exc:
            logger.debug("Periodic update check skipped: %s", exc)

    def shutdown(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)
        self.audio.stop()

    def reload_jobs(self) -> None:
        if not self.scheduler.running:
            return
        interval = int(self.db.get_setting("calendar_sync_interval_seconds", 60))
        self.scheduler.reschedule_job(
            "calendar_sync",
            trigger="interval",
            seconds=max(15, interval),
        )

    def sync_cycle(self) -> None:
        with self._lock:
            settings = self.db.get_settings()
            trigger_mode = settings.get("trigger_mode", "fake")
            calendar_source = settings.get("calendar_source", "google")
            window_start, window_end = self._sync_window_bounds(settings)
            source = self._cache_source(str(calendar_source), str(trigger_mode))
            start_buffer_minutes = int(settings.get("start_buffer_minutes", 2))
            end_buffer_minutes = int(settings.get("end_buffer_minutes", 3))
            try:
                calendar_blocks: list[TriggerBlock] | None = None
                if trigger_mode == "fake":
                    blocks = self._load_fake_blocks()
                elif calendar_source == "ics":
                    blocks = self._load_ics_blocks(
                        str(trigger_mode),
                        window_start,
                        window_end,
                        settings,
                    )
                elif trigger_mode == "freebusy":
                    if calendar_source == "google":
                        blocks, calendar_blocks = self._load_google_freebusy_blocks(
                            window_start,
                            window_end,
                            settings,
                        )
                    else:
                        blocks = self.calendar_client.fetch_freebusy_blocks(
                            self.db.enabled_calendar_ids(),
                            window_start,
                            window_end,
                        )
                else:
                    blocks = self.calendar_client.fetch_title_match_blocks(
                        self.db.enabled_calendar_ids(),
                        window_start,
                        window_end,
                        self.db.get_title_rules(),
                        bool(settings.get("debug_store_event_summaries", False)),
                    )
                if calendar_blocks is None:
                    blocks = self._filter_blocks(blocks, settings)
                    calendar_blocks = list(blocks)
                self.calendar_blocks = list(calendar_blocks)
                playback_blocks = apply_buffers(
                    merge_blocks(blocks),
                    start_buffer_minutes,
                    end_buffer_minutes,
                )
                self.current_blocks = playback_blocks
                if trigger_mode != "fake":
                    self.db.replace_trigger_cache(
                        source,
                        blocks,
                        start_buffer_minutes,
                        end_buffer_minutes,
                    )
                self.last_sync_ok = True
                self.last_sync_message = f"Synced {len(self.calendar_blocks)} block(s)"
                self.last_sync_at = utcnow_iso()
                logger.info(
                    "Calendar sync complete: source=%s trigger_mode=%s blocks=%s",
                    calendar_source,
                    trigger_mode,
                    len(self.calendar_blocks),
                )
            except Exception as exc:
                if trigger_mode != "fake":
                    self.current_blocks = merge_blocks(self.db.get_cached_blocks(source))
                    self.calendar_blocks = self.db.get_cached_calendar_blocks(source)
                self.last_sync_ok = False
                self.last_sync_message = f"Sync warning: {exc}"
                self.last_sync_at = utcnow_iso()
                logger.warning(
                    "Calendar sync failed: source=%s trigger_mode=%s error=%s",
                    calendar_source,
                    trigger_mode,
                    exc,
                    exc_info=True,
                )
            self.evaluate_playback()

    def evaluate_playback(self) -> None:
        settings = self.db.get_settings()
        manual_state = self._manual_state()
        now = datetime.now(timezone.utc)
        decision = should_play(now, settings, self.current_blocks, manual_state)
        active_block = next(
            (block for block in self.current_blocks if block.start_time <= now <= block.end_time),
            None,
        )
        base_volume = int(settings.get("volume_percent", DEFAULT_VOLUME_PERCENT))
        sounds_by_id = {sound.id: sound for sound in self.db.list_sounds()}
        presets_list = self.db.list_sound_presets()
        presets_by_id = {preset.id: preset for preset in presets_list}

        scene_override = resolve_active_scene_override(
            now,
            settings,
            self.db.list_daypart_scenes(),
            self.db.list_rule_scene_bindings(),
            active_block,
            presets_by_id=presets_by_id,
        )
        self._active_scene_name = scene_override.name if scene_override else ""

        plan = compute_adaptive_playback(
            now,
            settings,
            base_should_play=decision.should_play,
            base_reason=decision.reason,
            active_block=active_block,
            base_volume_percent=base_volume,
            scene_override=scene_override,
            last_chime_key=self._last_chime_key,
        )
        self._ending_soon = plan.ending_soon
        self._effective_volume_percent = plan.effective_volume_percent

        mix_layers = self.db.resolve_sound_mix_layers()
        effective_layers = self._resolve_layers_with_scene_and_noise(
            settings,
            mix_layers,
            scene_override.preset_id if scene_override else "",
            sounds_by_id,
            presets_by_id,
        )
        playback_source = None
        if effective_layers:
            try:
                playback_source = self.sound_mixer.playback_source(
                    effective_layers,
                    settings=settings,
                )
                self.audio.clear_error()
            except RuntimeError as exc:
                # If ffmpeg isn't available and noise generator is sole active source, fall back directly
                if len(effective_layers) == 1 and effective_layers[0].sound.id == -1:
                    playback_source = effective_layers[0].sound.path
                    self.audio.clear_error()
                else:
                    self.audio.report_error(str(exc))
                    logger.warning("Layered mix unavailable: %s", exc)

        self.audio.fade_in_seconds = int(settings.get("fade_in_seconds", 0))
        if plan.should_play and playback_source and playback_source.exists():
            self.audio.start(playback_source, plan.effective_volume_percent)
            self.audio.set_volume(plan.effective_volume_percent)
        else:
            self.audio.stop(int(settings.get("fade_out_seconds", 0)))

        if plan.should_trigger_chime and plan.end_warning_key:
            self._last_chime_key = plan.end_warning_key
            try:
                chime_path = self.ensure_chime_asset()
                chime_vol = max(15, min(80, plan.effective_volume_percent))
                self.audio.test(chime_path, chime_vol, seconds=3)
            except Exception as exc:
                logger.warning("Soft chime playback failed: %s", exc)

        audio_status = self.audio.status()
        is_muted = bool(manual_state.mute_until and manual_state.mute_until > now)
        is_manual = bool(
            manual_state.manual_play_until and manual_state.manual_play_until > now
        )
        lights_scene = resolve_runtime_light_scene(
            lights_enabled=bool(settings.get("lights_enabled", False)),
            audio_error=bool(audio_status.get("error")),
            muted=is_muted,
            manual_active=is_manual,
            session_active=bool(plan.should_play),
        )
        light_settings = dict(settings)
        if lights_scene not in {"off", "error"}:
            if plan.led_color_override:
                light_settings[f"lights_{lights_scene}_color"] = plan.led_color_override
            if plan.led_effect_override:
                light_settings[f"lights_{lights_scene}_effect"] = plan.led_effect_override
        if self.lights_controller is not None:
            self.lights_controller.sync_runtime_state(light_settings, lights_scene)

        active_sound_label = self.sound_mixer.describe_layers(effective_layers)
        self.db.set_state(
            "status_snapshot",
            {
                "reason": plan.reason,
                "playing": self.audio.is_playing(),
                "active_now": is_now_in_active_block(now, self.current_blocks),
                "ending_soon": plan.ending_soon,
                "active_scene_name": self._active_scene_name,
                "effective_volume_percent": plan.effective_volume_percent,
                "updated_at": utcnow_iso(),
            },
        )
        event_signature = (
            audio_status["state"],
            plan.reason,
            is_muted,
            is_manual,
            plan.ending_soon,
            active_sound_label,
            self._active_scene_name,
            plan.effective_volume_percent,
        )
        if self._last_event_signature != event_signature:
            self._last_event_signature = event_signature
            dispatch_state_event_async(
                settings,
                {
                    "event": "state_change",
                    "state": audio_status["state"],
                    "reason": plan.reason,
                    "muted": is_muted,
                    "manual_active": is_manual,
                    "ending_soon": plan.ending_soon,
                    "active_sound": active_sound_label,
                    "active_scene": self._active_scene_name,
                    "volume_percent": plan.effective_volume_percent,
                    "lights_scene": lights_scene,
                    "timestamp": utcnow_iso(),
                },
            )

    def manual_play(self) -> None:
        now = datetime.now(timezone.utc)
        minutes = int(self.db.get_setting("manual_play_duration_minutes", 60))
        self.db.set_state("mute_until", None)
        self.db.set_state(
            "manual_play_until",
            (now + timedelta(minutes=minutes)).isoformat(),
        )
        self.evaluate_playback()

    def manual_stop(self) -> None:
        self.db.set_state("manual_play_until", None)
        self.audio.stop(int(self.db.get_setting("fade_out_seconds", 0)))
        self.evaluate_playback()

    def mute_for(self, minutes: int) -> None:
        until = datetime.now(timezone.utc) + timedelta(minutes=minutes)
        self.db.set_state("mute_until", until.isoformat())
        self.evaluate_playback()

    def current_session_mute_until(
        self,
        now: datetime | None = None,
    ) -> datetime | None:
        current_time = now or datetime.now(timezone.utc)
        settings = self.db.get_settings()
        start_buffer_minutes = int(settings.get("start_buffer_minutes", 2))
        end_buffer_minutes = int(settings.get("end_buffer_minutes", 3))
        candidate_until: datetime | None = None

        for block in sorted(self.calendar_blocks, key=lambda item: item.start_time):
            playback_start = block.start_time - timedelta(minutes=start_buffer_minutes)
            playback_end = block.end_time + timedelta(minutes=end_buffer_minutes)
            if not (playback_start <= current_time <= playback_end):
                continue
            if candidate_until is None or playback_end < candidate_until:
                candidate_until = playback_end

        return candidate_until

    def mute_current_session(self) -> bool:
        mute_until = self.current_session_mute_until()
        if mute_until is None:
            return False
        self.db.set_state("mute_until", mute_until.isoformat())
        self.audio.stop(int(self.db.get_setting("fade_out_seconds", 0)))
        self.evaluate_playback()
        return True

    def clear_mute(self) -> None:
        self.db.set_state("mute_until", None)
        self.evaluate_playback()

    def add_fake_block(self, start_in_minutes: int, duration_minutes: int) -> None:
        start = datetime.now(timezone.utc) + timedelta(minutes=start_in_minutes)
        end = start + timedelta(minutes=duration_minutes)
        payload = self.db.get_state("fake_blocks", [])
        payload.append(
            {
                "start_time": start.isoformat(),
                "end_time": end.isoformat(),
            }
        )
        self.db.set_state("fake_blocks", payload)
        self.sync_cycle()

    def clear_fake_blocks(self) -> None:
        self.db.set_state("fake_blocks", [])
        self.sync_cycle()

    def get_status(self) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        settings = self.db.get_settings()
        manual_state = self._manual_state()
        is_muted = bool(manual_state.mute_until and now < manual_state.mute_until)
        is_manual = bool(
            manual_state.manual_play_until and now < manual_state.manual_play_until
        )
        active_block = next(
            (block for block in self.current_blocks if block.start_time <= now <= block.end_time),
            None,
        )
        next_block = get_next_block(now, self.current_blocks)
        snapshot = self.db.get_state("status_snapshot", {})
        mix_layers = self.db.resolve_sound_mix_layers()
        audio_status = self.audio.status()
        lights_enabled = bool(settings.get("lights_enabled", False))
        lights_scene = resolve_runtime_light_scene(
            lights_enabled=lights_enabled,
            audio_error=bool(audio_status.get("error")),
            muted=is_muted,
            manual_active=is_manual,
            session_active=bool(audio_status.get("state") == "playing"),
        )
        active_mute_until = (
            manual_state.mute_until.isoformat()
            if is_muted and manual_state.mute_until is not None
            else None
        )
        active_manual_until = (
            manual_state.manual_play_until.isoformat()
            if is_manual and manual_state.manual_play_until is not None
            else None
        )
        return {
            "state": audio_status["state"],
            "detail": snapshot.get("reason", self.last_sync_message),
            "trigger_mode": settings.get("trigger_mode", "fake"),
            "calendar_source": settings.get("calendar_source", "google"),
            "active_sound": self.sound_mixer.describe_layers(mix_layers),
            "layer_count": len(mix_layers),
            "volume_percent": settings.get(
                "volume_percent",
                DEFAULT_VOLUME_PERCENT,
            ),
            "effective_volume_percent": (
                self._effective_volume_percent
                if self._effective_volume_percent is not None
                else settings.get("volume_percent", DEFAULT_VOLUME_PERCENT)
            ),
            "active_block": active_block,
            "next_block": next_block,
            "last_sync_message": self.last_sync_message,
            "last_sync_at": self.last_sync_at,
            "last_sync_ok": self.last_sync_ok,
            "muted": is_muted,
            "mute_until": active_mute_until,
            "manual_active": is_manual,
            "manual_play_until": active_manual_until,
            "lights_enabled": lights_enabled,
            "lights_scene": lights_scene,
            "ending_soon": self._ending_soon,
            "active_scene_name": self._active_scene_name,
            "noise_gen_enabled": bool(settings.get("noise_gen_enabled", False)),
            "noise_gen_type": str(settings.get("noise_gen_type", "speech_shaped")),
        }

    def _manual_state(self) -> ManualState:
        manual_play_until = self.db.get_state("manual_play_until")
        mute_until = self.db.get_state("mute_until")
        return ManualState(
            manual_play_until=(
                datetime.fromisoformat(manual_play_until)
                if manual_play_until
                else None
            ),
            mute_until=datetime.fromisoformat(mute_until) if mute_until else None,
        )

    def _load_fake_blocks(self) -> list[TriggerBlock]:
        payload = self.db.get_state("fake_blocks", [])
        now = datetime.now(timezone.utc)
        blocks = []
        retained = []
        for item in payload:
            end_time = datetime.fromisoformat(item["end_time"])
            if end_time < now - timedelta(minutes=1):
                continue
            retained.append(item)
            blocks.append(
                TriggerBlock(
                    start_time=datetime.fromisoformat(item["start_time"]),
                    end_time=end_time,
                    source="fake",
                )
            )
        if retained != payload:
            self.db.set_state("fake_blocks", retained)
        return blocks

    def _filter_blocks(
        self,
        blocks: list[TriggerBlock],
        settings: dict[str, Any],
    ) -> list[TriggerBlock]:
        max_duration = int(settings.get("max_event_duration_minutes", 240))
        filtered: list[TriggerBlock] = []
        for block in blocks:
            if settings.get("ignore_all_day_events", True) and block.is_all_day:
                continue
            duration_minutes = int((block.end_time - block.start_time).total_seconds() / 60)
            if duration_minutes > max_duration:
                continue
            filtered.append(block)
        return filtered

    def _cache_source(self, calendar_source: str, trigger_mode: str) -> str:
        if trigger_mode == "fake":
            return "fake"
        return f"{calendar_source}:{trigger_mode}"

    def _sync_window_bounds(
        self,
        settings: dict[str, Any],
        now: datetime | None = None,
    ) -> tuple[datetime, datetime]:
        current_time = now or datetime.now(timezone.utc)
        local_now = current_time.astimezone(
            resolve_timezone(str(settings.get("timezone_name", "system")))
        )
        days_since_sunday = (local_now.weekday() + 1) % 7
        week_start = (local_now - timedelta(days=days_since_sunday)).replace(
            hour=0,
            minute=0,
            second=0,
            microsecond=0,
        )
        week_end = week_start + timedelta(days=7)
        window_start = week_start.astimezone(timezone.utc)
        window_end = max(
            current_time + timedelta(hours=self.LOOKAHEAD_HOURS),
            week_end.astimezone(timezone.utc),
        )
        return window_start, window_end

    def calendar_blocks_for_window(
        self,
        window_start: datetime,
        window_end: datetime,
    ) -> list[TriggerBlock]:
        settings = self.db.get_settings()
        trigger_mode = str(settings.get("trigger_mode", "fake"))
        calendar_source = str(settings.get("calendar_source", "google"))

        if trigger_mode == "fake":
            return [
                block
                for block in self._load_fake_blocks()
                if block.end_time > window_start and block.start_time < window_end
            ]

        if calendar_source == "ics":
            blocks = self._load_ics_blocks(
                trigger_mode,
                window_start,
                window_end,
                settings,
            )
            return self._filter_blocks(blocks, settings)

        if trigger_mode == "freebusy":
            _playback_blocks, calendar_blocks = self._load_google_freebusy_blocks(
                window_start,
                window_end,
                settings,
            )
            return calendar_blocks

        blocks = self.calendar_client.fetch_title_match_blocks(
            self.db.enabled_calendar_ids(),
            window_start,
            window_end,
            self.db.get_title_rules(),
            bool(settings.get("debug_store_event_summaries", False)),
        )
        return self._filter_blocks(blocks, settings)

    def _load_google_freebusy_blocks(
        self,
        window_start: datetime,
        window_end: datetime,
        settings: dict[str, Any],
    ) -> tuple[list[TriggerBlock], list[TriggerBlock]]:
        try:
            display_blocks = self.calendar_client.fetch_display_blocks(
                self.db.enabled_calendar_ids(),
                window_start,
                window_end,
            )
            filtered_blocks = self._filter_blocks(display_blocks, settings)
            return (filtered_blocks, list(filtered_blocks))
        except Exception as exc:
            logger.info(
                "Google freebusy detail fetch failed, using merged busy windows: %s",
                exc,
            )
        busy_blocks = self.calendar_client.fetch_freebusy_blocks(
            self.db.enabled_calendar_ids(),
            window_start,
            window_end,
        )
        filtered_blocks = self._filter_blocks(busy_blocks, settings)
        return (filtered_blocks, list(filtered_blocks))

    def _load_ics_blocks(
        self,
        trigger_mode: str,
        window_start: datetime,
        window_end: datetime,
        settings: dict[str, Any],
    ) -> list[TriggerBlock]:
        ignore_all_day_events = bool(settings.get("ignore_all_day_events", True))
        if trigger_mode == "freebusy":
            return self.ics_calendar_client.fetch_freebusy_blocks(
                self.db.enabled_ics_feeds(),
                window_start,
                window_end,
                ignore_all_day_events=ignore_all_day_events,
            )
        return self.ics_calendar_client.fetch_title_match_blocks(
            self.db.enabled_ics_feeds(),
            window_start,
            window_end,
            self.db.get_title_rules(),
            bool(settings.get("debug_store_event_summaries", False)),
            ignore_all_day_events=ignore_all_day_events,
        )
