from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Literal

PolarState = Literal["day", "night"]

# The usual sunrise/sunset threshold: the upper limb of the sun touches the
# horizon after accounting for refraction and the sun's apparent radius.
SUNRISE_ALTITUDE_DEGREES = -0.8333
SECONDS_PER_DAY = 86400


@dataclass(frozen=True, slots=True)
class SolarTimes:
    """Local sunrise/sunset times calculated for one calendar date.

    The times are naive local clock times. ``polar`` is None on normal days,
    otherwise "day" or "night" and sunrise/sunset are both None.
    """

    day: date
    sunrise: time | None
    sunset: time | None
    solar_noon: time
    polar: PolarState | None = None


def local_now() -> datetime:
    """Return the current time with the machine's local UTC offset attached."""
    return datetime.now().astimezone()


def local_utc_offset_minutes(now: datetime) -> int:
    """Return the UTC offset that applies to ``now``.

    Naive datetimes are interpreted as the machine's current local time.
    """
    if now.tzinfo is None:
        now = now.astimezone()
    offset = now.utcoffset()
    if offset is None:
        raise ValueError("datetime does not have a UTC offset")
    return round(offset.total_seconds() / 60)


def _julian_day(day: date, utc_minutes: float) -> float:
    year, month = day.year, day.month
    if month <= 2:
        year -= 1
        month += 12
    century = year // 100
    correction = 2 - century + century // 4
    return (
        math.floor(365.25 * (year + 4716))
        + math.floor(30.6001 * (month + 1))
        + day.day
        + correction
        - 1524.5
        + utc_minutes / 1440.0
    )


def _solar_position(julian_day: float) -> tuple[float, float]:
    """Return (declination in degrees, equation of time in minutes)."""
    radians = math.pi / 180.0
    century = (julian_day - 2451545.0) / 36525.0

    mean_longitude = (
        280.46646
        + century * (36000.76983 + 0.0003032 * century)
    ) % 360.0
    mean_anomaly = 357.52911 + century * (35999.05029 - 0.0001537 * century)
    eccentricity = 0.016708634 - century * (
        0.000042037 + 0.0000001267 * century
    )
    equation_of_center = (
        math.sin(math.radians(mean_anomaly))
        * (1.914602 - century * (0.004817 + 0.000014 * century))
        + math.sin(math.radians(2.0 * mean_anomaly))
        * (0.019993 - 0.000101 * century)
        + math.sin(math.radians(3.0 * mean_anomaly)) * 0.000289
    )
    omega = 125.04 - 1934.136 * century
    apparent_longitude = (
        mean_longitude
        + equation_of_center
        - 0.00569
        - 0.00478 * math.sin(math.radians(omega))
    )
    mean_obliquity = (
        23.0
        + (26.0 + (21.448 - century * (46.815 + century * (0.00059 - century * 0.001813))) / 60.0)
        / 60.0
    )
    obliquity = mean_obliquity + 0.00256 * math.cos(math.radians(omega))
    declination = math.degrees(
        math.asin(
            math.sin(math.radians(obliquity))
            * math.sin(math.radians(apparent_longitude))
        )
    )

    y = math.tan(math.radians(obliquity) / 2.0) ** 2
    equation_of_time = 4.0 * math.degrees(
        y * math.sin(math.radians(2.0 * mean_longitude))
        - 2.0 * eccentricity * math.sin(math.radians(mean_anomaly))
        + 4.0 * eccentricity * y
        * math.sin(math.radians(mean_anomaly))
        * math.cos(math.radians(2.0 * mean_longitude))
        - 0.5 * y * y * math.sin(math.radians(4.0 * mean_longitude))
        - 1.25 * eccentricity * eccentricity
        * math.sin(math.radians(2.0 * mean_anomaly))
    )
    return declination, equation_of_time


def _clock_time(minutes: float) -> time:
    seconds = round(minutes * 60.0) % SECONDS_PER_DAY
    hour, remainder = divmod(seconds, 3600)
    minute, second = divmod(remainder, 60)
    return time(hour, minute, second)


def solar_times(
    day: date,
    *,
    latitude: float,
    longitude: float,
    utc_offset_minutes: int,
) -> SolarTimes:
    """Calculate sunrise, sunset, and solar noon locally using NOAA formulas.

    The calculation uses the UTC offset that applies during that local day.
    On DST transition days a single offset cannot describe both the morning
    and the evening, so those two days may be off by the DST shift.
    """
    local_noon_utc_minutes = 720.0 - utc_offset_minutes
    julian_day = _julian_day(day, local_noon_utc_minutes)
    declination, equation_of_time = _solar_position(julian_day)

    solar_noon_minutes = (
        720.0
        - 4.0 * longitude
        - equation_of_time
        + utc_offset_minutes
    )

    latitude_radians = math.radians(latitude)
    declination_radians = math.radians(declination)
    altitude_radians = math.radians(SUNRISE_ALTITUDE_DEGREES)
    cos_denominator = math.cos(latitude_radians) * math.cos(declination_radians)
    cos_hour_angle = (
        math.sin(altitude_radians)
        - math.sin(latitude_radians) * math.sin(declination_radians)
    ) / cos_denominator

    polar: PolarState | None = None
    if abs(cos_denominator) < 1e-12:
        noon_altitude_sine = (
            math.sin(latitude_radians) * math.sin(declination_radians)
            + math.cos(latitude_radians) * math.cos(declination_radians)
        )
        polar = "day" if noon_altitude_sine > math.sin(altitude_radians) else "night"
    elif cos_hour_angle <= -1.0:
        polar = "day"
    elif cos_hour_angle >= 1.0:
        polar = "night"

    if polar is not None:
        return SolarTimes(
            day=day,
            sunrise=None,
            sunset=None,
            solar_noon=_clock_time(solar_noon_minutes),
            polar=polar,
        )

    hour_angle_degrees = math.degrees(math.acos(cos_hour_angle))
    daylight_minutes = 8.0 * hour_angle_degrees
    return SolarTimes(
        day=day,
        sunrise=_clock_time(solar_noon_minutes - daylight_minutes / 2.0),
        sunset=_clock_time(solar_noon_minutes + daylight_minutes / 2.0),
        solar_noon=_clock_time(solar_noon_minutes),
        polar=None,
    )
