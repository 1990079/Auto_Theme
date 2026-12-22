import io
import logging
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from auto_theme_scheduler.config import (
    BackgroundConfig,
    LocationConfig,
    ScheduleConfig,
    save_config,
)
from auto_theme_scheduler.daemon import run_daemon
from auto_theme_scheduler.errors import LocationError, ThemeApplyError, WallpaperError
from auto_theme_scheduler.locations import ResolvedLocation
from auto_theme_scheduler.windows import ThemeSnapshot

NOW = datetime(
    2026,
    12,
    19,
    18,
    30,
    tzinfo=timezone(timedelta(hours=8)),
)
BEIJING = LocationConfig(
    mode="manual",
    label="北京",
    latitude=39.9042,
    longitude=116.4074,
)
URUMQI = LocationConfig(
    mode="manual",
    label="乌鲁木齐",
    latitude=43.8256,
    longitude=87.6168,
)


def quiet_logger():
    logger = logging.getLogger("auto_theme_scheduler_tests")
    logger.handlers.clear()
    logger.addHandler(logging.NullHandler())
    logger.propagate = False
    return logger


class FakeStore:
    def __init__(self):
        self.mode = None
        self.writes = []

    def read(self):
        return ThemeSnapshot(
            apps_light=None if self.mode is None else self.mode == "light",
            system_light=None if self.mode is None else self.mode == "light",
        )

    def write(self, mode):
        self.mode = mode
        self.writes.append(mode)


class FakeResolver:
    def __init__(self, failing_modes=()):
        self.calls = []
        self.failing_modes = set(failing_modes)

    def __call__(self, config):
        self.calls.append(config)
        if config.mode in self.failing_modes:
            raise LocationError(f"{config.mode} location is unavailable")
        if config.mode == "auto":
            return ResolvedLocation(
                label="Windows location",
                latitude=39.9042,
                longitude=116.4074,
                source="auto",
                accuracy_m=25.0,
            )
        assert config.latitude is not None and config.longitude is not None
        return ResolvedLocation(
            label=config.label or "manual",
            latitude=config.latitude,
            longitude=config.longitude,
            source="manual",
        )


class ScriptedStop:
    def __init__(self, waits_until_stop=1, on_wait=None):
        self.remaining = waits_until_stop
        self.waits = []
        self._on_wait = on_wait

    def wait(self, timeout_seconds):
        self.waits.append(timeout_seconds)
        if self._on_wait is not None:
            callback = self._on_wait
            self._on_wait = None
            callback()
        self.remaining -= 1
        return self.remaining <= 0


class RunDaemonTests(unittest.TestCase):
    def save(self, path, location=BEIJING, interval=30, revision=0):
        save_config(
            path,
            ScheduleConfig(
                location=location,
                check_interval_seconds=interval,
                location_revision=revision,
            ),
        )

    def run_daemon(
        self,
        path,
        store,
        stop,
        resolver,
        now=NOW,
        broadcast=lambda: True,
        wallpaper=None,
    ):
        return run_daemon(
            path,
            store=store,
            stop=stop,
            logger=quiet_logger(),
            now_fn=lambda: now,
            broadcast=broadcast,
            resolver=resolver,
            wallpaper=wallpaper,
        )

    def test_resolves_location_once_and_applies_dark_mode_at_night(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            self.save(path)
            store = FakeStore()
            stop = ScriptedStop()
            resolver = FakeResolver()

            code = self.run_daemon(path, store, stop, resolver)

        self.assertEqual(code, 0)
        self.assertEqual(len(resolver.calls), 1)
        self.assertEqual(store.writes, ["dark"])
        self.assertEqual(stop.waits, [30.0])

    def test_applies_light_mode_during_the_day(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            self.save(path)
            store = FakeStore()
            stop = ScriptedStop()
            resolver = FakeResolver()
            midday = NOW.replace(hour=12, minute=0)

            self.run_daemon(path, store, stop, resolver, now=midday)

        self.assertEqual(store.writes, ["light"])
        self.assertEqual(stop.waits, [30.0])

    def test_changing_location_recalculates_the_schedule_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            self.save(path)
            store = FakeStore()
            stop = ScriptedStop(
                waits_until_stop=2,
                on_wait=lambda: self.save(path, location=URUMQI),
            )
            resolver = FakeResolver()

            code = self.run_daemon(path, store, stop, resolver)

        self.assertEqual(code, 0)
        self.assertEqual(len(resolver.calls), 2)
        self.assertEqual(store.writes, ["dark", "light"])
        self.assertEqual(stop.waits, [30.0, 30.0])

    def test_location_revision_change_recalculates_the_same_location(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            self.save(path)
            store = FakeStore()
            stop = ScriptedStop(
                waits_until_stop=2,
                on_wait=lambda: self.save(path, location=BEIJING, revision=1),
            )
            resolver = FakeResolver()

            self.run_daemon(path, store, stop, resolver)

        self.assertEqual(len(resolver.calls), 2)
        self.assertEqual(store.writes, ["dark"])
        self.assertEqual(stop.waits, [30.0, 30.0])

    def test_changing_only_the_check_interval_does_not_resolve_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            self.save(path)
            store = FakeStore()
            stop = ScriptedStop(
                waits_until_stop=2,
                on_wait=lambda: self.save(path, location=BEIJING, interval=60),
            )
            resolver = FakeResolver()

            self.run_daemon(path, store, stop, resolver)

        self.assertEqual(len(resolver.calls), 1)
        self.assertEqual(stop.waits, [30.0, 60.0])

    def test_changing_the_date_does_not_calculate_a_new_schedule(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            self.save(path)
            store = FakeStore()
            stop = ScriptedStop(waits_until_stop=2)
            resolver = FakeResolver()
            next_day = NOW + timedelta(days=1)

            original_run = run_daemon

            code = original_run(
                path,
                store=store,
                stop=stop,
                logger=quiet_logger(),
                now_fn=lambda: next_day,
                broadcast=lambda: True,
                resolver=resolver,
            )

        self.assertEqual(code, 0)
        self.assertEqual(len(resolver.calls), 1)

    def test_invalid_reload_keeps_the_previous_schedule(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            self.save(path)
            store = FakeStore()
            stop = ScriptedStop(
                waits_until_stop=2,
                on_wait=lambda: path.write_text("not json", encoding="utf-8"),
            )
            resolver = FakeResolver()

            code = self.run_daemon(path, store, stop, resolver)

        self.assertEqual(code, 0)
        self.assertEqual(len(resolver.calls), 1)
        self.assertEqual(store.writes, ["dark"])
        self.assertEqual(stop.waits, [30.0, 30.0])

    def test_failed_location_change_keeps_the_previous_schedule(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            self.save(path)
            store = FakeStore()
            stop = ScriptedStop(
                waits_until_stop=2,
                on_wait=lambda: self.save(path, location=LocationConfig(mode="auto")),
            )
            resolver = FakeResolver(failing_modes=("auto",))

            code = self.run_daemon(path, store, stop, resolver)

        self.assertEqual(code, 0)
        self.assertEqual(len(resolver.calls), 2)
        self.assertEqual(store.writes, ["dark"])
        self.assertEqual(stop.waits, [30.0, 30.0])

    def test_location_failure_at_startup_returns_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            self.save(path, location=LocationConfig(mode="auto"))
            store = FakeStore()
            stop = ScriptedStop()
            resolver = FakeResolver(failing_modes=("auto",))

            code = self.run_daemon(path, store, stop, resolver)

        self.assertEqual(code, 1)
        self.assertEqual(store.writes, [])
        self.assertEqual(stop.waits, [])

    def test_retries_after_an_apply_failure_on_the_next_cycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            self.save(path)

            class FlakyStore(FakeStore):
                attempts = 0

                def write(self, mode):
                    self.attempts += 1
                    if self.attempts == 1:
                        raise ThemeApplyError("registry denied")
                    super().write(mode)

            store = FlakyStore()
            stop = ScriptedStop(waits_until_stop=2)
            resolver = FakeResolver()

            code = self.run_daemon(path, store, stop, resolver)

        self.assertEqual(code, 0)
        self.assertEqual(store.attempts, 2)
        self.assertEqual(store.writes, ["dark"])
        self.assertEqual(len(resolver.calls), 1)

    def test_invalid_config_returns_error_without_touching_theme(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text('{"location": {"mode": "manual"}}', encoding="utf-8")
            store = FakeStore()
            stop = ScriptedStop()
            resolver = FakeResolver()

            code = self.run_daemon(path, store, stop, resolver)

        self.assertEqual(code, 1)
        self.assertEqual(store.writes, [])
        self.assertEqual(stop.waits, [])

    def test_waits_one_second_minimum_near_a_transition(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            self.save(path)
            store = FakeStore()
            stop = ScriptedStop()
            resolver = FakeResolver()
            just_before_sunset = NOW.replace(hour=16, minute=51, second=26, microsecond=500000)

            self.run_daemon(path, store, stop, resolver, now=just_before_sunset)

        self.assertEqual(store.writes, ["light"])
        self.assertEqual(stop.waits, [1.0])


class FakeWallpaper:
    def __init__(self, *, failing=False, current="C:\\Windows\\old-wallpaper.png"):
        self.current_path = current
        self.failing = failing
        self.set_paths = []

    def current(self):
        return self.current_path

    def set(self, path):
        if self.failing:
            raise WallpaperError("wallpaper access denied")
        self.set_paths.append(path)
        self.current_path = path


class RunDaemonWallpaperTests(unittest.TestCase):
    def save(self, path, backgrounds, *, check_interval_seconds=30):
        save_config(
            path,
            ScheduleConfig(
                location=BEIJING,
                check_interval_seconds=check_interval_seconds,
                backgrounds=backgrounds,
            ),
        )

    def run_with_wallpaper(self, path, store, stop, wallpaper, now=NOW):
        return run_daemon(
            path,
            store=store,
            stop=stop,
            logger=quiet_logger(),
            now_fn=lambda: now,
            broadcast=lambda: True,
            resolver=FakeResolver(),
            wallpaper=wallpaper,
        )

    def test_applies_the_dark_background_at_night(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            light = root / "light.png"
            dark = root / "dark.png"
            light.touch()
            dark.touch()
            path = root / "config.json"
            self.save(path, BackgroundConfig(light=str(light), dark=str(dark)))
            wallpaper = FakeWallpaper()

            code = self.run_with_wallpaper(
                path, FakeStore(), ScriptedStop(), wallpaper
            )

        self.assertEqual(code, 0)
        self.assertEqual(wallpaper.set_paths, [str(dark.resolve())])
        self.assertEqual(wallpaper.current(), str(dark.resolve()))

    def test_applies_the_light_background_during_the_day(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            light = root / "light.png"
            dark = root / "dark.png"
            light.touch()
            dark.touch()
            path = root / "config.json"
            self.save(path, BackgroundConfig(light=str(light), dark=str(dark)))
            wallpaper = FakeWallpaper()
            midday = NOW.replace(hour=12, minute=0)

            self.run_with_wallpaper(
                path, FakeStore(), ScriptedStop(), wallpaper, now=midday
            )

        self.assertEqual(wallpaper.set_paths, [str(light.resolve())])
        self.assertEqual(wallpaper.current(), str(light.resolve()))

    def test_background_change_is_applied_without_recalculating_location(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            light = root / "light.png"
            dark = root / "dark.png"
            light.touch()
            dark.touch()
            path = root / "config.json"
            self.save(path, BackgroundConfig())
            store = FakeStore()
            resolver = FakeResolver()
            wallpaper = FakeWallpaper()

            def publish_dark_background():
                self.save(
                    path,
                    BackgroundConfig(light=str(light), dark=str(dark)),
                )

            code = run_daemon(
                path,
                store=store,
                stop=ScriptedStop(waits_until_stop=2, on_wait=publish_dark_background),
                logger=quiet_logger(),
                now_fn=lambda: NOW,
                broadcast=lambda: True,
                resolver=resolver,
                wallpaper=wallpaper,
            )

        self.assertEqual(code, 0)
        self.assertEqual(len(resolver.calls), 1)
        self.assertEqual(store.writes, ["dark"])
        self.assertEqual(wallpaper.set_paths, [str(dark.resolve())])

    def test_wallpaper_failure_is_logged_and_does_not_stop_scheduling(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dark = root / "dark.png"
            dark.touch()
            path = root / "config.json"
            self.save(path, BackgroundConfig(dark=str(dark)))
            store = FakeStore()
            stop = ScriptedStop(waits_until_stop=2)
            wallpaper = FakeWallpaper(failing=True)
            log_output = io.StringIO()
            logger = quiet_logger()
            logger.addHandler(logging.StreamHandler(log_output))

            code = run_daemon(
                path,
                store=store,
                stop=stop,
                logger=logger,
                now_fn=lambda: NOW,
                broadcast=lambda: True,
                resolver=FakeResolver(),
                wallpaper=wallpaper,
            )

        self.assertEqual(code, 0)
        self.assertEqual(store.writes, ["dark"])
        self.assertEqual(stop.waits, [30.0, 30.0])
        self.assertEqual(wallpaper.set_paths, [])
        self.assertIn("wallpaper access denied", log_output.getvalue())


if __name__ == "__main__":
    unittest.main()
