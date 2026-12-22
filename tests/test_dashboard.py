from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from auto_theme_scheduler.config import (
    BackgroundConfig,
    LocationConfig,
    ScheduleConfig,
    save_config,
)
from auto_theme_scheduler.dashboard import (
    DashboardController,
    describe_times,
    mode_name,
    theme_name,
)
from auto_theme_scheduler.locations import ResolvedLocation
from auto_theme_scheduler.solar import SolarTimes

TZ = timezone(timedelta(hours=8))
NOW = datetime(2026, 12, 19, 12, 0, tzinfo=TZ)
BEIJING = LocationConfig(mode="manual", label="北京", latitude=39.9042, longitude=116.4074)
SHANGHAI = LocationConfig(mode="manual", label="上海", latitude=31.2304, longitude=121.4737)


class FakeStore:
    def __init__(self, theme: dict[str, str]) -> None:
        self.theme = theme

    def read(self) -> SimpleNamespace:
        return SimpleNamespace(mode=self.theme["theme"])


class DashboardControllerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config_path = Path(self.temp.name) / "config.json"
        self.now = NOW
        self.theme = {"theme": "light"}
        self.running = False
        self.startup: str | None = None
        self.resolver_calls: list[LocationConfig] = []

    def resolver(self, location: LocationConfig) -> ResolvedLocation:
        self.resolver_calls.append(location)
        return ResolvedLocation(
            label=location.label,
            latitude=location.latitude,
            longitude=location.longitude,
            source="manual",
        )

    def save(self, config: ScheduleConfig) -> None:
        save_config(self.config_path, config)

    def controller(self) -> DashboardController:
        return DashboardController(
            self.config_path,
            now_fn=lambda: self.now,
            resolver=self.resolver,
            store_factory=lambda: FakeStore(self.theme),
            running_fn=lambda: self.running,
            startup_reader=lambda: self.startup,
        )

    def test_first_refresh_builds_schedule_and_reports_state(self) -> None:
        self.save(ScheduleConfig(location=BEIJING))
        state = self.controller().refresh()

        self.assertEqual(len(self.resolver_calls), 1)
        self.assertEqual(state.current_theme, "light")
        self.assertEqual(state.due_mode, "light")
        self.assertEqual(state.schedule.times.day, NOW.date())
        self.assertEqual(state.next_switch, datetime.combine(NOW.date(), state.schedule.times.sunset, tzinfo=TZ))
        self.assertEqual(state.next_mode, "dark")
        self.assertFalse(state.daemon_running)
        self.assertFalse(state.startup_enabled)
        self.assertEqual(state.log_path, Path(self.temp.name) / "auto-theme.log")
        self.assertEqual(state.location.label, "北京")

    def test_periodic_refresh_keeps_schedule_until_location_or_revision_changes(self) -> None:
        first = ScheduleConfig(location=BEIJING)
        self.save(first)
        controller = self.controller()
        controller.refresh()
        self.assertEqual(len(self.resolver_calls), 1)

        changed_backgrounds = replace(
            first,
            check_interval_seconds=60,
            backgrounds=BackgroundConfig(light="C:\\bg\\light.png"),
        )
        self.save(changed_backgrounds)
        self.now = NOW + timedelta(days=1)
        state = controller.refresh()
        self.assertEqual(len(self.resolver_calls), 1)
        self.assertEqual(state.schedule.times.day, NOW.date())
        self.assertEqual(state.config.backgrounds.light, "C:\\bg\\light.png")
        self.assertEqual(state.config.check_interval_seconds, 60)

        moved = replace(changed_backgrounds, location=SHANGHAI)
        self.save(moved)
        state = controller.refresh()
        self.assertEqual(len(self.resolver_calls), 2)
        self.assertEqual(state.location.label, "上海")
        self.assertEqual(state.schedule.times.day, self.now.date())
        self.assertEqual(state.config.backgrounds.light, "C:\\bg\\light.png")

    def test_forced_refresh_rebuilds_and_reads_runtime_status(self) -> None:
        self.save(ScheduleConfig(location=BEIJING))
        self.running = True
        self.startup = "pythonw.exe launcher --config config.json run"
        controller = self.controller()
        controller.refresh()
        state = controller.refresh(force=True)

        self.assertEqual(len(self.resolver_calls), 2)
        self.assertTrue(state.daemon_running)
        self.assertTrue(state.startup_enabled)
        self.assertEqual(state.startup_command, self.startup)

    def test_evening_reports_dark_and_next_switch_is_tomorrow_sunrise(self) -> None:
        self.now = datetime(2026, 12, 19, 20, 0, tzinfo=TZ)
        self.theme["theme"] = "dark"
        self.save(ScheduleConfig(location=BEIJING))
        state = self.controller().refresh()

        self.assertEqual(state.current_theme, "dark")
        self.assertEqual(state.due_mode, "dark")
        self.assertIsNotNone(state.next_switch)
        self.assertEqual(state.next_switch.date(), NOW.date() + timedelta(days=1))
        self.assertEqual(state.next_switch.time(), state.schedule.times.sunrise)
        self.assertEqual(state.next_mode, "light")

    def test_polar_day_has_no_next_switch(self) -> None:
        self.now = datetime(2026, 6, 21, 12, 0, tzinfo=TZ)
        polar = LocationConfig(mode="manual", label="Svalbard", latitude=78.2232, longitude=15.6267)
        self.save(ScheduleConfig(location=polar))
        state = self.controller().refresh()

        self.assertEqual(state.schedule.times.polar, "day")
        self.assertEqual(state.due_mode, "light")
        self.assertIsNone(state.next_switch)
        self.assertIsNone(state.next_mode)


class DashboardTextTests(unittest.TestCase):
    def test_chinese_mode_and_theme_names(self) -> None:
        self.assertEqual(mode_name("light"), "浅色")
        self.assertEqual(mode_name("dark"), "深色")
        self.assertEqual(theme_name("light"), "浅色")
        self.assertEqual(theme_name("dark"), "深色")
        self.assertEqual(theme_name("mixed"), "浅色 + 深色（不一致）")
        self.assertEqual(theme_name("something-new"), "something-new")

    def test_describe_normal_and_polar_times(self) -> None:
        normal = SolarTimes(
            day=datetime(2026, 12, 19).date(),
            sunrise=time(7, 31, 8),
            sunset=time(16, 51, 27),
            solar_noon=time(12, 11, 18),
        )
        self.assertEqual(describe_times(normal), "日出 07:31:08  ·  日落 16:51:27")
        polar_day = replace(normal, sunrise=None, sunset=None, polar="day")
        polar_night = replace(normal, sunrise=None, sunset=None, polar="night")
        self.assertEqual(describe_times(polar_day), "极昼 · 全天浅色")
        self.assertEqual(describe_times(polar_night), "极夜 · 全天深色")


if __name__ == "__main__":
    unittest.main()
