from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from .errors import ConfigError

LocationMode = Literal["auto", "manual"]
BackgroundMode = Literal["light", "dark"]

DEFAULT_CHECK_INTERVAL_SECONDS = 30
MIN_CHECK_INTERVAL_SECONDS = 5
MAX_CHECK_INTERVAL_SECONDS = 3600
MAX_LOCATION_LABEL_LENGTH = 80
MAX_BACKGROUND_PATH_LENGTH = 1024
SUPPORTED_BACKGROUND_EXTENSIONS = frozenset({".bmp", ".jpg", ".jpeg", ".png"})
CONFIG_FILENAME = "config.json"
APP_DIR_NAME = "AutoThemeScheduler"
ALLOWED_FIELDS = frozenset(
    {"location", "check_interval_seconds", "location_revision", "backgrounds"}
)
LOCATION_FIELDS = frozenset({"mode", "label", "latitude", "longitude"})
BACKGROUND_FIELDS = frozenset({"light", "dark"})
LEGACY_FIELDS = frozenset({"light_start", "dark_start"})


@dataclass(frozen=True, slots=True)
class BackgroundConfig:
    """Optional desktop background image for each theme mode."""

    light: str = ""
    dark: str = ""

    def for_mode(self, mode: BackgroundMode) -> str:
        return self.light if mode == "light" else self.dark


@dataclass(frozen=True, slots=True)
class LocationConfig:
    mode: LocationMode = "auto"
    label: str = ""
    latitude: float | None = None
    longitude: float | None = None


@dataclass(frozen=True, slots=True)
class ScheduleConfig:
    location: LocationConfig = field(default_factory=LocationConfig)
    check_interval_seconds: int = DEFAULT_CHECK_INTERVAL_SECONDS
    location_revision: int = 0
    backgrounds: BackgroundConfig = field(default_factory=BackgroundConfig)


def validate_location(location: LocationConfig) -> None:
    if not isinstance(location, LocationConfig):
        raise ConfigError("location must be a LocationConfig")
    if location.mode not in ("auto", "manual"):
        raise ConfigError("location.mode must be 'auto' or 'manual'")
    if not isinstance(location.label, str):
        raise ConfigError("location.label must be a string")
    if len(location.label) > MAX_LOCATION_LABEL_LENGTH:
        raise ConfigError(
            f"location.label must be at most {MAX_LOCATION_LABEL_LENGTH} characters"
        )

    if location.mode == "auto":
        if location.label or location.latitude is not None or location.longitude is not None:
            raise ConfigError(
                "automatic location does not accept label, latitude, or longitude"
            )
        return

    if location.latitude is None or location.longitude is None:
        raise ConfigError("manual location requires both latitude and longitude")
    _validate_coordinate(location.latitude, "location.latitude", -90.0, 90.0)
    _validate_coordinate(location.longitude, "location.longitude", -180.0, 180.0)


def _validate_coordinate(value: object, field_name: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{field_name} must be a number")
    numeric = float(value)
    if not math.isfinite(numeric):
        raise ConfigError(f"{field_name} must be a finite number")
    if not minimum <= numeric <= maximum:
        raise ConfigError(
            f"{field_name} must be between {minimum:g} and {maximum:g}, got {numeric}"
        )
    return numeric


def parse_location(value: object) -> LocationConfig:
    if not isinstance(value, dict):
        raise ConfigError("location must be a JSON object")

    unknown = sorted(set(value) - LOCATION_FIELDS)
    if unknown:
        joined = ", ".join(repr(name) for name in unknown)
        raise ConfigError(f"unknown location field(s): {joined}")

    mode = value.get("mode", "auto")
    if mode not in ("auto", "manual"):
        raise ConfigError("location.mode must be 'auto' or 'manual'")

    if mode == "auto":
        extras = sorted(set(value) - {"mode"})
        if extras:
            joined = ", ".join(repr(name) for name in extras)
            raise ConfigError(f"automatic location does not accept: {joined}")
        return LocationConfig(mode="auto")

    label_value = value.get("label", "")
    if not isinstance(label_value, str):
        raise ConfigError("location.label must be a string")
    label = label_value.strip()
    if len(label) > MAX_LOCATION_LABEL_LENGTH:
        raise ConfigError(
            f"location.label must be at most {MAX_LOCATION_LABEL_LENGTH} characters"
        )

    if "latitude" not in value or "longitude" not in value:
        missing = "latitude" if "latitude" not in value else "longitude"
        raise ConfigError(f"manual location requires {missing}")

    latitude = _validate_coordinate(
        value["latitude"], "location.latitude", -90.0, 90.0
    )
    longitude = _validate_coordinate(
        value["longitude"], "location.longitude", -180.0, 180.0
    )
    return LocationConfig(
        mode="manual",
        label=label,
        latitude=latitude,
        longitude=longitude,
    )


def _clean_background_path(value: object, field_name: str) -> str:
    if not isinstance(value, str):
        raise ConfigError(f"{field_name} must be a string")
    cleaned = value.strip()
    if len(cleaned) > MAX_BACKGROUND_PATH_LENGTH:
        raise ConfigError(
            f"{field_name} must be at most {MAX_BACKGROUND_PATH_LENGTH} characters"
        )
    return cleaned


def _validate_background_path_format(path: str, field_name: str) -> None:
    if not path:
        return
    if not Path(path).is_absolute():
        raise ConfigError(f"{field_name} must be an absolute path")
    if Path(path).suffix.lower() not in SUPPORTED_BACKGROUND_EXTENSIONS:
        raise ConfigError(
            f"{field_name} must be a .bmp, .jpg, .jpeg, or .png image"
        )


def validate_backgrounds(backgrounds: BackgroundConfig) -> None:
    if not isinstance(backgrounds, BackgroundConfig):
        raise ConfigError("backgrounds must be a BackgroundConfig")
    for mode in ("light", "dark"):
        field_name = f"backgrounds.{mode}"
        path = _clean_background_path(getattr(backgrounds, mode), field_name)
        _validate_background_path_format(path, field_name)


def parse_backgrounds(value: object) -> BackgroundConfig:
    if not isinstance(value, dict):
        raise ConfigError("backgrounds must be a JSON object")
    unknown = sorted(set(value) - BACKGROUND_FIELDS)
    if unknown:
        joined = ", ".join(repr(name) for name in unknown)
        raise ConfigError(f"unknown background field(s): {joined}")

    paths: dict[str, str] = {}
    for mode in ("light", "dark"):
        field_name = f"backgrounds.{mode}"
        if mode not in value:
            paths[mode] = ""
            continue
        path = _clean_background_path(value[mode], field_name)
        _validate_background_path_format(path, field_name)
        paths[mode] = path
    return BackgroundConfig(light=paths["light"], dark=paths["dark"])


def parse_config(data: object) -> ScheduleConfig:
    if not isinstance(data, dict):
        raise ConfigError("config root must be a JSON object")

    legacy = sorted(set(data) & LEGACY_FIELDS)
    if legacy:
        joined = ", ".join(repr(name) for name in legacy)
        raise ConfigError(
            f"fixed-time field(s) {joined} are no longer supported; "
            "configure 'location' and let the scheduler calculate sunrise/sunset"
        )

    unknown = sorted(set(data) - ALLOWED_FIELDS)
    if unknown:
        joined = ", ".join(repr(name) for name in unknown)
        raise ConfigError(f"unknown config field(s): {joined}")

    defaults = ScheduleConfig()
    location = (
        parse_location(data["location"])
        if "location" in data
        else defaults.location
    )
    check_interval = data.get("check_interval_seconds", defaults.check_interval_seconds)
    validate_check_interval(check_interval)
    location_revision = data.get("location_revision", defaults.location_revision)
    validate_location_revision(location_revision)
    backgrounds = (
        parse_backgrounds(data["backgrounds"])
        if "backgrounds" in data
        else defaults.backgrounds
    )

    return ScheduleConfig(
        location=location,
        check_interval_seconds=check_interval,
        location_revision=location_revision,
        backgrounds=backgrounds,
    )


def validate_location_revision(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConfigError("location_revision must be a non-negative integer")
    return value


def validate_check_interval(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(
            "check_interval_seconds must be an integer between "
            f"{MIN_CHECK_INTERVAL_SECONDS} and {MAX_CHECK_INTERVAL_SECONDS}"
        )
    if not MIN_CHECK_INTERVAL_SECONDS <= value <= MAX_CHECK_INTERVAL_SECONDS:
        raise ConfigError(
            "check_interval_seconds must be between "
            f"{MIN_CHECK_INTERVAL_SECONDS} and {MAX_CHECK_INTERVAL_SECONDS}, got {value}"
        )
    return value


def default_config_path() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    return base / APP_DIR_NAME / CONFIG_FILENAME


def _location_payload(location: LocationConfig) -> dict[str, Any]:
    if location.mode == "auto":
        return {"mode": "auto"}
    payload: dict[str, Any] = {"mode": "manual"}
    if location.label:
        payload["label"] = location.label
    payload["latitude"] = float(location.latitude)
    payload["longitude"] = float(location.longitude)
    return payload


def save_config(path: str | os.PathLike[str], config: ScheduleConfig) -> None:
    validate_location(config.location)
    validate_check_interval(config.check_interval_seconds)
    validate_location_revision(config.location_revision)
    validate_backgrounds(config.backgrounds)
    target = Path(path)
    payload = {
        "location": _location_payload(config.location),
        "check_interval_seconds": config.check_interval_seconds,
        "location_revision": config.location_revision,
    }
    light_background = config.backgrounds.light.strip()
    dark_background = config.backgrounds.dark.strip()
    if light_background or dark_background:
        payload["backgrounds"] = {
            "light": light_background,
            "dark": dark_background,
        }
    text = json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    temp_path = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temp_path.write_text(text, encoding="utf-8")
        os.replace(temp_path, target)
    except OSError as exc:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise ConfigError(f"cannot write config at {target}: {exc}") from exc


def load_config(path: str | os.PathLike[str]) -> ScheduleConfig:
    target = Path(path)
    if not target.exists():
        config = ScheduleConfig()
        save_config(target, config)
        return config

    try:
        raw = target.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ConfigError(f"cannot read config at {target}: {exc}") from exc

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ConfigError(
            f"invalid JSON in {target}: line {exc.lineno}, column {exc.colno}: {exc.msg}"
        ) from exc

    try:
        return parse_config(data)
    except ConfigError as exc:
        raise ConfigError(f"invalid config at {target}: {exc}") from exc


def describe_config(config: ScheduleConfig) -> str:
    location = config.location
    if location.mode == "auto":
        location_text = "automatic location"
    else:
        label = location.label or "manual"
        location_text = (
            f"manual location {label!r} "
            f"({location.latitude:.4f}, {location.longitude:.4f})"
        )
    return (
        f"{location_text}, "
        f"checked every {config.check_interval_seconds}s"
    )
