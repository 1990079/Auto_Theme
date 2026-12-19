from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from .config import LocationConfig
from .locations import (
    ResolvedLocation,
    location_description,
    resolve_location,
)
from .solar import SolarTimes, local_utc_offset_minutes, solar_times

LocationResolver = Callable[[LocationConfig], ResolvedLocation]


@dataclass(frozen=True, slots=True)
class SolarSchedule:
    location: ResolvedLocation
    times: SolarTimes


def build_solar_schedule(
    location: LocationConfig,
    now: datetime,
    *,
    resolver: LocationResolver = resolve_location,
) -> SolarSchedule:
    """Resolve the location and calculate its solar times for one local day.

    Callers decide when to call this. The daemon calls it at startup and when
    the configured location changes, not continuously.
    """
    resolved = resolver(location)
    times = solar_times(
        now.date(),
        latitude=resolved.latitude,
        longitude=resolved.longitude,
        utc_offset_minutes=local_utc_offset_minutes(now),
    )
    return SolarSchedule(location=resolved, times=times)


def schedule_description(times: SolarTimes) -> str:
    if times.polar == "day":
        return "light all day (polar day)"
    if times.polar == "night":
        return "dark all day (polar night)"
    assert times.sunrise is not None and times.sunset is not None
    return (
        f"light {times.sunrise:%H:%M:%S}-{times.sunset:%H:%M:%S} "
        "(sunrise-sunset)"
    )


def describe_solar_schedule(schedule: SolarSchedule) -> str:
    return (
        f"{location_description(schedule.location)}; "
        f"{schedule_description(schedule.times)}; "
        f"solar times for {schedule.times.day.isoformat()}"
    )
