from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping


logger = logging.getLogger(__name__)

DEFAULT_SOUND_PROFILE_ID = "natural"
DEFAULT_SPEAKER_PROFILE_ID = "generic_small_speakers"
ADVANCED_EQ_PLACEHOLDER = """[
  {\"freq_hz\": 1200, \"gain_db\": 1.5, \"q\": 1.0},
  {\"freq_hz\": 2600, \"gain_db\": -1.0, \"q\": 1.2}
]"""


@dataclass(slots=True, frozen=True)
class ShelfSettings:
    freq_hz: int
    gain_db: float

    def to_payload(self) -> dict[str, float | int]:
        return {
            "freq_hz": self.freq_hz,
            "gain_db": self.gain_db,
        }


@dataclass(slots=True, frozen=True)
class EqBand:
    freq_hz: int
    gain_db: float
    q: float = 1.0

    def to_payload(self) -> dict[str, float | int]:
        return {
            "freq_hz": self.freq_hz,
            "gain_db": self.gain_db,
            "q": self.q,
        }


@dataclass(slots=True, frozen=True)
class SoundProfile:
    id: str
    display_name: str
    description: str
    highpass_hz: int
    low_shelf: ShelfSettings | None = None
    high_shelf: ShelfSettings | None = None
    eq_bands: tuple[EqBand, ...] = ()
    limiter_ceiling_db: float = -1.0


@dataclass(slots=True, frozen=True)
class SpeakerProfile:
    id: str
    display_name: str
    description: str
    default_profile: str
    min_highpass_hz: int
    limiter_ceiling_db: float | None = None
    eq_correction: tuple[EqBand, ...] = ()


@dataclass(slots=True, frozen=True)
class EffectiveAudioProfile:
    sound_profile_id: str
    sound_profile_name: str
    sound_profile_description: str
    speaker_profile_id: str
    speaker_profile_name: str
    highpass_hz: int
    low_shelf: ShelfSettings | None
    high_shelf: ShelfSettings | None
    eq_bands: tuple[EqBand, ...]
    limiter_ceiling_db: float
    advanced_enabled: bool
    unsafe_highpass_override: bool
    warnings: tuple[str, ...] = ()
    used_fallback_profile: bool = False

    def to_payload(self) -> dict[str, Any]:
        return {
            "sound_profile_id": self.sound_profile_id,
            "sound_profile_name": self.sound_profile_name,
            "speaker_profile_id": self.speaker_profile_id,
            "speaker_profile_name": self.speaker_profile_name,
            "highpass_hz": self.highpass_hz,
            "low_shelf": self.low_shelf.to_payload() if self.low_shelf else None,
            "high_shelf": self.high_shelf.to_payload() if self.high_shelf else None,
            "eq_bands": [band.to_payload() for band in self.eq_bands],
            "limiter_ceiling_db": self.limiter_ceiling_db,
            "advanced_enabled": self.advanced_enabled,
            "unsafe_highpass_override": self.unsafe_highpass_override,
            "warnings": list(self.warnings),
            "used_fallback_profile": self.used_fallback_profile,
        }


class AudioProfileValidationError(ValueError):
    pass


FALLBACK_NATURAL_PROFILE = SoundProfile(
    id=DEFAULT_SOUND_PROFILE_ID,
    display_name="Natural",
    description="Balanced, soft, general-purpose sound.",
    highpass_hz=80,
    low_shelf=ShelfSettings(freq_hz=140, gain_db=1.5),
    high_shelf=ShelfSettings(freq_hz=7000, gain_db=-1.0),
    limiter_ceiling_db=-1.0,
)

FALLBACK_GENERIC_SPEAKER_PROFILE = SpeakerProfile(
    id=DEFAULT_SPEAKER_PROFILE_ID,
    display_name="Generic Small Speakers",
    description="Safe starting point for compact desktop or Raspberry Pi speaker setups.",
    default_profile="small_speaker_safe",
    min_highpass_hz=100,
    limiter_ceiling_db=-2.0,
)


class AudioProfileStore:
    """Loads bundled audio profile JSON and applies speaker safety rules.

    The bundled JSON files are the source of truth for presets. The hardcoded
    fallback profiles only exist so playback can continue safely if a bundled or
    custom JSON file is missing or malformed.
    """

    def __init__(
        self,
        *,
        bundled_root: Path | None = None,
        custom_root: Path | None = None,
    ) -> None:
        self.bundled_root = bundled_root or (Path(__file__).resolve().parent / "profiles")
        self.custom_root = custom_root

    def list_sound_profiles(self) -> list[SoundProfile]:
        profiles = self._load_sound_profiles()
        return sorted(
            profiles.values(),
            key=lambda profile: (
                0 if profile.id == DEFAULT_SOUND_PROFILE_ID else 1,
                profile.display_name.casefold(),
            ),
        )

    def list_speaker_profiles(self) -> list[SpeakerProfile]:
        profiles = self._load_speaker_profiles()
        return sorted(
            profiles.values(),
            key=lambda profile: (
                0 if profile.id == DEFAULT_SPEAKER_PROFILE_ID else 1,
                profile.display_name.casefold(),
            ),
        )

    def resolve(self, settings: Mapping[str, Any]) -> EffectiveAudioProfile:
        sound_profiles = self._load_sound_profiles()
        speaker_profiles = self._load_speaker_profiles()
        warnings: list[str] = []

        selected_speaker_profile_id = str(
            settings.get("speaker_profile_id") or DEFAULT_SPEAKER_PROFILE_ID
        )

        speaker_profile = speaker_profiles.get(selected_speaker_profile_id)
        if speaker_profile is None:
            warnings.append(
                "Selected speaker profile was unavailable, so SoundMask fell back to Generic Small Speakers."
            )
            speaker_profile = speaker_profiles.get(
                DEFAULT_SPEAKER_PROFILE_ID,
                FALLBACK_GENERIC_SPEAKER_PROFILE,
            )
            selected_speaker_profile_id = speaker_profile.id

        requested_sound_profile = str(
            settings.get("sound_profile_id", DEFAULT_SOUND_PROFILE_ID) or ""
        ).strip()
        preferred_sound_profile_id = (
            requested_sound_profile
            or speaker_profile.default_profile
            or DEFAULT_SOUND_PROFILE_ID
        )

        sound_profile = sound_profiles.get(preferred_sound_profile_id)
        used_fallback_profile = False
        if sound_profile is None:
            fallback_profile = sound_profiles.get(
                DEFAULT_SOUND_PROFILE_ID,
                FALLBACK_NATURAL_PROFILE,
            )
            warnings.append(
                f"Selected sound profile was unavailable, so SoundMask fell back to {fallback_profile.display_name}."
            )
            sound_profile = fallback_profile
            preferred_sound_profile_id = sound_profile.id
            used_fallback_profile = True

        advanced_enabled = _truthy(settings.get("advanced_audio_settings_enabled"))
        unsafe_highpass_override = _truthy(
            settings.get("advanced_audio_allow_unsafe_highpass")
        )

        highpass_hz = sound_profile.highpass_hz
        low_shelf = sound_profile.low_shelf
        high_shelf = sound_profile.high_shelf
        eq_bands = list(sound_profile.eq_bands)
        limiter_ceiling_db = sound_profile.limiter_ceiling_db

        eq_bands.extend(speaker_profile.eq_correction)
        if speaker_profile.limiter_ceiling_db is not None:
            limiter_ceiling_db = min(
                limiter_ceiling_db,
                speaker_profile.limiter_ceiling_db,
            )

        if advanced_enabled:
            advanced_highpass = _optional_int(settings.get("advanced_audio_highpass_hz"))
            if advanced_highpass is not None:
                highpass_hz = advanced_highpass

            advanced_low_shelf = _optional_shelf(
                settings.get("advanced_audio_low_shelf_freq_hz"),
                settings.get("advanced_audio_low_shelf_gain_db"),
            )
            if advanced_low_shelf is not None:
                low_shelf = advanced_low_shelf

            advanced_high_shelf = _optional_shelf(
                settings.get("advanced_audio_high_shelf_freq_hz"),
                settings.get("advanced_audio_high_shelf_gain_db"),
            )
            if advanced_high_shelf is not None:
                high_shelf = advanced_high_shelf

            advanced_eq_raw = settings.get("advanced_audio_eq_bands_json", "")
            if str(advanced_eq_raw).strip():
                try:
                    eq_bands.extend(parse_eq_band_payload_json(str(advanced_eq_raw)))
                except AudioProfileValidationError as exc:
                    warnings.append(
                        f"Advanced EQ bands were ignored because they were invalid: {exc}"
                    )

            advanced_limiter = _optional_float(
                settings.get("advanced_audio_limiter_ceiling_db")
            )
            if advanced_limiter is not None:
                limiter_ceiling_db = advanced_limiter

        if highpass_hz < speaker_profile.min_highpass_hz and not unsafe_highpass_override:
            warnings.append(
                f"High-pass was clamped to {speaker_profile.min_highpass_hz} Hz to protect the selected speaker profile."
            )
            highpass_hz = speaker_profile.min_highpass_hz

        if speaker_profile.limiter_ceiling_db is not None:
            limiter_ceiling_db = min(
                limiter_ceiling_db,
                speaker_profile.limiter_ceiling_db,
            )

        limiter_ceiling_db = max(-12.0, min(float(limiter_ceiling_db), -0.1))

        return EffectiveAudioProfile(
            sound_profile_id=preferred_sound_profile_id,
            sound_profile_name=sound_profile.display_name,
            sound_profile_description=sound_profile.description,
            speaker_profile_id=selected_speaker_profile_id,
            speaker_profile_name=speaker_profile.display_name,
            highpass_hz=highpass_hz,
            low_shelf=low_shelf,
            high_shelf=high_shelf,
            eq_bands=tuple(eq_bands),
            limiter_ceiling_db=limiter_ceiling_db,
            advanced_enabled=advanced_enabled,
            unsafe_highpass_override=unsafe_highpass_override,
            warnings=tuple(warnings),
            used_fallback_profile=used_fallback_profile,
        )

    def get_sound_profile(self, profile_id: str) -> SoundProfile | None:
        return self._load_sound_profiles().get(profile_id)

    def get_speaker_profile(self, profile_id: str) -> SpeakerProfile | None:
        return self._load_speaker_profiles().get(profile_id)

    def _load_sound_profiles(self) -> dict[str, SoundProfile]:
        profiles: dict[str, SoundProfile] = {
            FALLBACK_NATURAL_PROFILE.id: FALLBACK_NATURAL_PROFILE
        }
        for path in self._profile_files("dsp"):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                profile = _parse_sound_profile_payload(payload)
            except (OSError, json.JSONDecodeError, AudioProfileValidationError) as exc:
                logger.warning("Skipping invalid DSP profile %s: %s", path, exc)
                continue
            profiles[profile.id] = profile
        return profiles

    def _load_speaker_profiles(self) -> dict[str, SpeakerProfile]:
        profiles: dict[str, SpeakerProfile] = {
            FALLBACK_GENERIC_SPEAKER_PROFILE.id: FALLBACK_GENERIC_SPEAKER_PROFILE
        }
        for path in self._profile_files("speakers"):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                profile = _parse_speaker_profile_payload(payload)
            except (OSError, json.JSONDecodeError, AudioProfileValidationError) as exc:
                logger.warning("Skipping invalid speaker profile %s: %s", path, exc)
                continue
            profiles[profile.id] = profile
        return profiles

    def _profile_files(self, group: str) -> list[Path]:
        files: list[Path] = []
        bundled_dir = self.bundled_root / group
        if bundled_dir.exists():
            files.extend(sorted(bundled_dir.glob("*.json")))
        if self.custom_root is not None:
            custom_dir = self.custom_root / group
            if custom_dir.exists():
                files.extend(sorted(custom_dir.glob("*.json")))
        return files


def parse_eq_band_payload_json(raw_value: str) -> tuple[EqBand, ...]:
    try:
        decoded = json.loads(raw_value)
    except json.JSONDecodeError as exc:
        raise AudioProfileValidationError("EQ bands must be valid JSON.") from exc
    if not isinstance(decoded, list):
        raise AudioProfileValidationError("EQ bands must be a JSON array.")
    return tuple(_parse_eq_band_payload(item) for item in decoded)


def _parse_sound_profile_payload(payload: Mapping[str, Any]) -> SoundProfile:
    if not isinstance(payload, Mapping):
        raise AudioProfileValidationError("Profile payload must be a JSON object.")
    eq_payload = payload.get("eq", [])
    if not isinstance(eq_payload, list):
        raise AudioProfileValidationError("eq must be an array.")
    return SoundProfile(
        id=_required_text(payload, "id"),
        display_name=_required_text(payload, "display_name"),
        description=_required_text(payload, "description"),
        highpass_hz=_bounded_int(payload.get("highpass_hz"), "highpass_hz", 20, 20000),
        low_shelf=_optional_payload_shelf(payload.get("low_shelf"), "low_shelf"),
        high_shelf=_optional_payload_shelf(payload.get("high_shelf"), "high_shelf"),
        eq_bands=tuple(
            _parse_eq_band_payload(item)
            for item in eq_payload
        ),
        limiter_ceiling_db=_bounded_float(
            payload.get("limiter_ceiling_db"),
            "limiter_ceiling_db",
            -12.0,
            -0.1,
        ),
    )


def _parse_speaker_profile_payload(payload: Mapping[str, Any]) -> SpeakerProfile:
    if not isinstance(payload, Mapping):
        raise AudioProfileValidationError("Speaker profile payload must be a JSON object.")
    eq_correction_payload = payload.get("eq_correction", [])
    if not isinstance(eq_correction_payload, list):
        raise AudioProfileValidationError("eq_correction must be an array.")
    return SpeakerProfile(
        id=_required_text(payload, "id"),
        display_name=_required_text(payload, "display_name"),
        description=_required_text(payload, "description"),
        default_profile=_required_text(payload, "default_profile"),
        min_highpass_hz=_bounded_int(
            payload.get("min_highpass_hz"),
            "min_highpass_hz",
            20,
            20000,
        ),
        limiter_ceiling_db=(
            _bounded_float(
                payload.get("limiter_ceiling_db"),
                "limiter_ceiling_db",
                -12.0,
                -0.1,
            )
            if payload.get("limiter_ceiling_db") is not None
            else None
        ),
        eq_correction=tuple(
            _parse_eq_band_payload(item)
            for item in eq_correction_payload
        ),
    )


def _parse_eq_band_payload(payload: Any) -> EqBand:
    if not isinstance(payload, Mapping):
        raise AudioProfileValidationError("Each EQ band must be a JSON object.")
    band_type = str(payload.get("type", "peak")).strip().lower()
    if band_type not in {"peak", ""}:
        raise AudioProfileValidationError("Only peak parametric EQ bands are supported.")
    return EqBand(
        freq_hz=_bounded_int(
            _mapping_value(payload, "freq_hz", "freq"),
            "freq_hz",
            20,
            20000,
        ),
        gain_db=_bounded_float(
            _mapping_value(payload, "gain_db", "gain"),
            "gain_db",
            -18.0,
            18.0,
        ),
        q=_bounded_float(payload.get("q", 1.0), "q", 0.1, 12.0),
    )


def _optional_payload_shelf(payload: Any, field_name: str) -> ShelfSettings | None:
    if payload in (None, ""):
        return None
    if not isinstance(payload, Mapping):
        raise AudioProfileValidationError(f"{field_name} must be an object.")
    return ShelfSettings(
        freq_hz=_bounded_int(
            _mapping_value(payload, "freq_hz", "freq"),
            f"{field_name}.freq_hz",
            20,
            20000,
        ),
        gain_db=_bounded_float(
            _mapping_value(payload, "gain_db", "gain"),
            f"{field_name}.gain_db",
            -18.0,
            18.0,
        ),
    )


def _optional_shelf(freq_raw: Any, gain_raw: Any) -> ShelfSettings | None:
    freq_value = "" if freq_raw is None else str(freq_raw).strip()
    gain_value = "" if gain_raw is None else str(gain_raw).strip()
    if not freq_value and not gain_value:
        return None
    freq_hz = _bounded_int(freq_raw, "shelf frequency", 20, 20000)
    gain_db = _bounded_float(gain_raw, "shelf gain", -18.0, 18.0)
    return ShelfSettings(freq_hz=freq_hz, gain_db=gain_db)


def _required_text(payload: Mapping[str, Any], field_name: str) -> str:
    value = str(payload.get(field_name, "")).strip()
    if not value:
        raise AudioProfileValidationError(f"{field_name} is required.")
    return value


def _mapping_value(payload: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in payload:
            return payload[key]
    return None


def _bounded_int(
    raw_value: Any,
    field_name: str,
    minimum: int,
    maximum: int,
) -> int:
    try:
        value = int(raw_value)
    except (TypeError, ValueError) as exc:
        raise AudioProfileValidationError(f"{field_name} must be a whole number.") from exc
    if value < minimum or value > maximum:
        raise AudioProfileValidationError(
            f"{field_name} must be between {minimum} and {maximum}."
        )
    return value


def _bounded_float(
    raw_value: Any,
    field_name: str,
    minimum: float,
    maximum: float,
) -> float:
    try:
        value = float(raw_value)
    except (TypeError, ValueError) as exc:
        raise AudioProfileValidationError(f"{field_name} must be a number.") from exc
    if value < minimum or value > maximum:
        raise AudioProfileValidationError(
            f"{field_name} must be between {minimum:g} and {maximum:g}."
        )
    return round(value, 3)


def _optional_int(raw_value: Any) -> int | None:
    if raw_value is None or str(raw_value).strip() == "":
        return None
    return _bounded_int(raw_value, "value", 20, 20000)


def _optional_float(raw_value: Any) -> float | None:
    if raw_value is None or str(raw_value).strip() == "":
        return None
    return _bounded_float(raw_value, "value", -18.0, 18.0)


def _truthy(raw_value: Any) -> bool:
    return str(raw_value).strip().lower() in {"1", "true", "on", "yes"}
