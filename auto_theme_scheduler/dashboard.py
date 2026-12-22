from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from .config import (
    BackgroundConfig,
    LocationConfig,
    ScheduleConfig,
    load_config,
)
from .core import Mode, mode_for_solar_time, next_transition
from .locations import ResolvedLocation, resolve_location
from .schedule import SolarSchedule, build_solar_schedule
from .solar import SolarTimes, local_now
from .startup import read_startup_command
from .windows import RegistryThemeStore, is_daemon_running

MODE_NAMES = {"light": "浅色", "dark": "深色"}
THEME_NAMES = {
    "light": "浅色",
    "dark": "深色",
    "mixed": "浅色 + 深色（不一致）",
    "unknown": "未知",
}


def mode_name(mode: Mode) -> str:
    return MODE_NAMES[mode]


def theme_name(theme: str) -> str:
    return THEME_NAMES.get(theme, theme)


def describe_times(times: SolarTimes) -> str:
    if times.polar == "day":
        return "极昼 · 全天浅色"
    if times.polar == "night":
        return "极夜 · 全天深色"
    assert times.sunrise is not None and times.sunset is not None
    return f"日出 {times.sunrise:%H:%M:%S}  ·  日落 {times.sunset:%H:%M:%S}"


@dataclass(frozen=True, slots=True)
class DashboardState:
    config_path: Path
    config: ScheduleConfig
    schedule: SolarSchedule
    now: datetime
    current_theme: str
    due_mode: Mode
    next_switch: datetime | None
    next_mode: Mode | None
    daemon_running: bool
    startup_command: str | None
    log_path: Path

    @property
    def startup_enabled(self) -> bool:
        return bool(self.startup_command)

    @property
    def backgrounds(self) -> BackgroundConfig:
        return self.config.backgrounds

    @property
    def location(self) -> ResolvedLocation:
        return self.schedule.location


class DashboardController:
    """Collect GUI state while keeping the solar-schedule cache policy.

    A complete refresh loads the config and current runtime status. The solar
    schedule is rebuilt only on the first refresh, when the configured location
    or its revision changes, or when ``force=True`` is explicitly requested.
    Automatic location therefore never runs on the GUI's periodic status poll.
    """

    def __init__(
        self,
        config_path: str | Path,
        *,
        now_fn: Callable[[], datetime] = local_now,
        resolver: Callable[[LocationConfig], ResolvedLocation] = resolve_location,
        store_factory: Callable[[], Any] = RegistryThemeStore,
        running_fn: Callable[[], bool] = is_daemon_running,
        startup_reader: Callable[[], str | None] = read_startup_command,
    ) -> None:
        self.config_path = Path(config_path)
        self.log_path = self.config_path.with_name("auto-theme.log")
        self._now_fn = now_fn
        self._resolver = resolver
        self._store_factory = store_factory
        self._running_fn = running_fn
        self._startup_reader = startup_reader
        self._schedule: SolarSchedule | None = None
        self._schedule_location: LocationConfig | None = None
        self._schedule_revision: int | None = None

    def refresh(self, *, force: bool = False) -> DashboardState:
        now = self._now_fn()
        config = load_config(self.config_path)
        if (
            force
            or self._schedule is None
            or self._schedule_location != config.location
            or self._schedule_revision != config.location_revision
        ):
            self._schedule = build_solar_schedule(
                config.location,
                now,
                resolver=self._resolver,
            )
            self._schedule_location = config.location
            self._schedule_revision = config.location_revision

        schedule = self._schedule
        assert schedule is not None
        due_mode = mode_for_solar_time(now, schedule.times)
        next_switch = next_transition(now, schedule.times)
        next_mode = (
            None if next_switch is None else mode_for_solar_time(next_switch, schedule.times)
        )
        return DashboardState(
            config_path=self.config_path,
            config=config,
            schedule=schedule,
            now=now,
            current_theme=self._store_factory().read().mode,
            due_mode=due_mode,
            next_switch=next_switch,
            next_mode=next_mode,
            daemon_running=self._running_fn(),
            startup_command=self._startup_reader(),
            log_path=self.log_path,
        )
