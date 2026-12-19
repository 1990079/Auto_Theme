from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal

from .config import LocationConfig, validate_location
from .errors import ConfigError, LocationError

LocationSource = Literal["auto", "manual"]


@dataclass(frozen=True, slots=True)
class DetectedLocation:
    latitude: float
    longitude: float
    accuracy_m: float | None = None


@dataclass(frozen=True, slots=True)
class ResolvedLocation:
    label: str
    latitude: float
    longitude: float
    source: LocationSource
    accuracy_m: float | None = None


@dataclass(frozen=True, slots=True)
class City:
    name: str
    latitude: float
    longitude: float
    aliases: tuple[str, ...] = ()


CITIES: tuple[City, ...] = (
    City("北京", 39.9042, 116.4074, ("beijing", "peking")),
    City("上海", 31.2304, 121.4737, ("shanghai",)),
    City("广州", 23.1291, 113.2644, ("guangzhou", "canton")),
    City("深圳", 22.5431, 114.0579, ("shenzhen",)),
    City("天津", 39.3434, 117.3616, ("tianjin",)),
    City("重庆", 29.5630, 106.5516, ("chongqing",)),
    City("成都", 30.5728, 104.0668, ("chengdu",)),
    City("武汉", 30.5928, 114.3055, ("wuhan",)),
    City("西安", 34.3416, 108.9398, ("xian", "xi'an")),
    City("南京", 32.0603, 118.7969, ("nanjing",)),
    City("杭州", 30.2741, 120.1551, ("hangzhou",)),
    City("苏州", 31.2989, 120.5853, ("suzhou",)),
    City("郑州", 34.7466, 113.6254, ("zhengzhou",)),
    City("长沙", 28.2282, 112.9388, ("changsha",)),
    City("沈阳", 41.8057, 123.4315, ("shenyang",)),
    City("青岛", 36.0671, 120.3826, ("qingdao",)),
    City("大连", 38.9140, 121.6147, ("dalian",)),
    City("济南", 36.6512, 117.1201, ("jinan",)),
    City("哈尔滨", 45.8038, 126.5349, ("harbin",)),
    City("长春", 43.8171, 125.3235, ("changchun",)),
    City("石家庄", 38.0428, 114.5149, ("shijiazhuang",)),
    City("太原", 37.8706, 112.5489, ("taiyuan",)),
    City("呼和浩特", 40.8424, 111.7493, ("hohhot", "huhehaote")),
    City("乌鲁木齐", 43.8256, 87.6168, ("urumqi", "wulumuqi")),
    City("兰州", 36.0611, 103.8343, ("lanzhou",)),
    City("西宁", 36.6171, 101.7782, ("xining",)),
    City("银川", 38.4872, 106.2309, ("yinchuan",)),
    City("合肥", 31.8206, 117.2272, ("hefei",)),
    City("南昌", 28.6820, 115.8579, ("nanchang",)),
    City("福州", 26.0745, 119.2965, ("fuzhou",)),
    City("厦门", 24.4798, 118.0894, ("xiamen",)),
    City("南宁", 22.8170, 108.3665, ("nanning",)),
    City("海口", 20.0440, 110.1999, ("haikou",)),
    City("贵阳", 26.6470, 106.6302, ("guiyang",)),
    City("昆明", 25.0389, 102.7183, ("kunming",)),
    City("拉萨", 29.6520, 91.1721, ("lhasa", "lasa")),
    City("香港", 22.3193, 114.1694, ("hong kong", "hongkong", "xianggang")),
    City("澳门", 22.1987, 113.5439, ("macau", "macao", "aomen")),
    City("台北", 25.0330, 121.5654, ("taipei", "taibei")),
    City("梅州", 24.2886, 116.1222, ("meizhou",)),
)


def find_city(query: str) -> City:
    normalized = query.strip().casefold()
    if not normalized:
        raise LocationError("city name must not be empty")
    matches = [
        city
        for city in CITIES
        if normalized == city.name.casefold()
        or normalized in (alias.casefold() for alias in city.aliases)
    ]
    if not matches:
        raise LocationError(
            f"unknown city {query!r}; run 'location list' to see supported cities"
        )
    if len(matches) > 1:
        names = ", ".join(city.name for city in matches)
        raise LocationError(f"city {query!r} is ambiguous: {names}")
    return matches[0]


def location_description(location: ResolvedLocation) -> str:
    description = (
        f"{location.label} ({location.latitude:.4f}, {location.longitude:.4f}) "
        f"[{location.source}]"
    )
    if location.accuracy_m is not None:
        description += f" accuracy {location.accuracy_m:.0f} m"
    return description


def resolve_location(
    config: LocationConfig,
    *,
    probe: Callable[[], DetectedLocation] | None = None,
) -> ResolvedLocation:
    validate_location(config)
    if config.mode == "manual":
        assert config.latitude is not None and config.longitude is not None
        label = config.label or f"{config.latitude:.4f}, {config.longitude:.4f}"
        return ResolvedLocation(
            label=label,
            latitude=float(config.latitude),
            longitude=float(config.longitude),
            source="manual",
        )

    detector = probe or windows_location
    try:
        detected = detector()
    except LocationError:
        raise
    except Exception as exc:
        raise LocationError(f"Windows location lookup failed: {exc}") from exc
    if not isinstance(detected, DetectedLocation):
        raise LocationError("Windows location lookup returned an unexpected value")

    try:
        validate_location(
            LocationConfig(
                mode="manual",
                label="Windows location",
                latitude=detected.latitude,
                longitude=detected.longitude,
            )
        )
    except ConfigError as exc:
        raise LocationError(f"Windows location returned an invalid position: {exc}") from exc

    return ResolvedLocation(
        label="Windows location",
        latitude=float(detected.latitude),
        longitude=float(detected.longitude),
        source="auto",
        accuracy_m=detected.accuracy_m,
    )


def _powershell_executable() -> str:
    system_root = os.environ.get("SystemRoot")
    if system_root:
        candidate = (
            Path(system_root)
            / "System32"
            / "WindowsPowerShell"
            / "v1.0"
            / "powershell.exe"
        )
        if candidate.is_file():
            return str(candidate)
    found = shutil.which("powershell.exe") or shutil.which("powershell")
    if not found:
        raise LocationError(
            "PowerShell is required for automatic location; use 'location set' manually"
        )
    return found


def windows_location(timeout_seconds: float = 25.0) -> DetectedLocation:
    script = Path(__file__).with_name("windows_location.ps1")
    if not script.is_file():
        raise LocationError(f"location helper is missing: {script}")

    command = [
        _powershell_executable(),
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script),
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise LocationError("Windows location request timed out") from exc
    except OSError as exc:
        raise LocationError(f"cannot start PowerShell for location: {exc}") from exc

    stdout = completed.stdout.strip()
    stderr = completed.stderr.strip()
    try:
        payload = json.loads(stdout) if stdout else None
    except json.JSONDecodeError as exc:
        detail = stderr or stdout or f"exit code {completed.returncode}"
        raise LocationError(f"Windows location helper failed: {detail}") from exc

    if not isinstance(payload, dict) or not payload.get("ok"):
        message = ""
        if isinstance(payload, dict):
            message = str(payload.get("error") or "")
        message = message or stderr or stdout or "unknown error"
        raise LocationError(
            f"Windows location is unavailable: {message}. "
            "Turn it on in Windows Settings > Privacy & security > Location, "
            "or use 'location set'."
        )

    try:
        latitude = float(payload["latitude"])
        longitude = float(payload["longitude"])
        accuracy = payload.get("accuracy_m")
        accuracy_m = float(accuracy) if accuracy is not None else None
    except (KeyError, TypeError, ValueError) as exc:
        raise LocationError("Windows location helper returned malformed data") from exc

    if not math.isfinite(latitude) or not math.isfinite(longitude):
        raise LocationError("Windows location helper returned a non-finite position")
    if accuracy_m is not None and not math.isfinite(accuracy_m):
        accuracy_m = None
    return DetectedLocation(
        latitude=latitude,
        longitude=longitude,
        accuracy_m=accuracy_m,
    )
