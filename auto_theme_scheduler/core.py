from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Literal

from .solar import SolarTimes

Mode = Literal["light", "dark"]


def mode_for_solar_time(now: datetime, times: SolarTimes) -> Mode:
    """Return the mode active at ``now`` for the given solar times.

    Light starts at sunrise (inclusive) and ends at sunset (exclusive).
    A polar day is light all day and a polar night is dark all day.
    """
    if times.polar == "day":
        return "light"
    if times.polar == "night":
        return "dark"
    if times.sunrise is None or times.sunset is None:
        raise ValueError("solar times must contain sunrise and sunset on normal days")

    current = time(now.hour, now.minute, now.second, now.microsecond)
    if times.sunrise < times.sunset:
        is_light = times.sunrise <= current < times.sunset
    else:
        is_light = current >= times.sunrise or current < times.sunset
    return "light" if is_light else "dark"


def next_transition(now: datetime, times: SolarTimes) -> datetime | None:
    """Return the first sunrise/sunset strictly after ``now``, if any."""
    if times.polar is not None:
        return None
    if times.sunrise is None or times.sunset is None:
        raise ValueError("solar times must contain sunrise and sunset on normal days")

    candidates = [
        datetime.combine(now.date(), times.sunrise, tzinfo=now.tzinfo),
        datetime.combine(now.date(), times.sunset, tzinfo=now.tzinfo),
    ]
    future = [candidate for candidate in candidates if candidate > now]
    if future:
        return min(future)

    tomorrow = now.date() + timedelta(days=1)
    return datetime.combine(tomorrow, min(times.sunrise, times.sunset), tzinfo=now.tzinfo)
