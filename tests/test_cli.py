import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from auto_theme_scheduler.cli import main
from auto_theme_scheduler.config import (
    BackgroundConfig,
    LocationConfig,
    ScheduleConfig,
    load_config,
    save_config,
)
from auto_theme_scheduler.errors import StartupError
from auto_theme_scheduler.locations import DetectedLocation
from auto_theme_scheduler.startup import (
    build_startup_command,
    daemon_command,
    write_startup_launcher,
)

NOW = datetime(
    2026,
    12,
    19,
    18,
    30,
    tzinfo=timezone(timedelta(hours=8)),
)


def run_cli(argv, now=NOW):
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(argv, now_fn=lambda: now)
    return code, out.getvalue(), err.getvalue()


def manual_config():
    return ScheduleConfig(
        location=LocationConfig(
            mode="manual",
            label="北京",
            latitude=39.9042,
            longitude=116.4074,
        ),
        check_interval_seconds=30,
    )


class CliStatusTests(unittest.TestCase):
    def test_status_prints_location_solar_schedule_and_next_switch(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            save_config(path, manual_config())

            code, out, err = run_cli(["--config", str(path), "status"])

        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        self.assertIn(f"config: {path}", out)
        self.assertIn("location: 北京 (39.9042, 116.4074) [manual]", out)
        self.assertIn("schedule: light 07:31:08-16:51:27 (sunrise-sunset)", out)
        self.assertIn("solar times: computed for 2026-12-19", out)
        self.assertIn("now: 2026-12-19 18:30:00 +0800", out)
        self.assertIn("scheduled mode: dark", out)
        self.assertIn("next switch: 2026-12-20 07:31:08 (light)", out)
        self.assertIn("current theme:", out)
        self.assertIn("startup:", out)
        self.assertIn("daemon:", out)

    def test_status_reports_automatic_location_and_accuracy(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            save_config(path, ScheduleConfig())

            with patch(
                "auto_theme_scheduler.locations.windows_location",
                return_value=DetectedLocation(
                    latitude=24.1863,
                    longitude=115.6711,
                    accuracy_m=202.0,
                ),
            ):
                code, out, err = run_cli(["--config", str(path), "status"])

        self.assertEqual(code, 0, err)
        self.assertIn(
            "location: Windows location (24.1863, 115.6711) [auto] accuracy 202 m",
            out,
        )

    def test_invalid_config_returns_one_with_error_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text("not json", encoding="utf-8")

            code, out, err = run_cli(["--config", str(path), "status"])

        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("error:", err)
        self.assertIn(str(path), err)


class CliApplyTests(unittest.TestCase):
    def test_apply_dry_run_reports_without_changing_the_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            save_config(path, manual_config())

            code, out, err = run_cli(["--config", str(path), "apply", "--dry-run"])

        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        self.assertIn("scheduled mode: dark", out)
        self.assertTrue(
            "no change" in out or "would change" in out,
            f"unexpected dry-run output: {out}",
        )


class CliLocationTests(unittest.TestCase):
    def test_location_set_by_city_saves_coordinates(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            save_config(path, ScheduleConfig())

            code, out, err = run_cli(
                ["--config", str(path), "location", "set", "--city", "北京"]
            )

            config = load_config(path)

        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        self.assertIn("location: 北京 (39.9042, 116.4074) [manual]", out)
        self.assertIn("schedule: light 07:31:08-16:51:27", out)
        self.assertEqual(
            config.location,
            LocationConfig(
                mode="manual",
                label="北京",
                latitude=39.9042,
                longitude=116.4074,
            ),
        )
        self.assertEqual(config.location_revision, 1)

    def test_location_set_by_coordinates_accepts_a_custom_label(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            save_config(path, ScheduleConfig())

            code, out, err = run_cli(
                [
                    "--config",
                    str(path),
                    "location",
                    "set",
                    "--lat",
                    "31.2304",
                    "--lng",
                    "121.4737",
                    "--label",
                    "家",
                ]
            )

            config = load_config(path)

        self.assertEqual(code, 0, err)
        self.assertIn("location: 家 (31.2304, 121.4737) [manual]", out)
        self.assertEqual(config.location.label, "家")
        self.assertEqual(config.location.latitude, 31.2304)
        self.assertEqual(config.location.longitude, 121.4737)

    def test_location_set_rejects_missing_or_mixed_arguments(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            save_config(path, ScheduleConfig())

            bad_arguments = [
                [],
                ["--lat", "39.9"],
                ["--lng", "116.4"],
                ["--city", "北京", "--lat", "39.9", "--lng", "116.4"],
            ]
            for arguments in bad_arguments:
                with self.subTest(arguments=arguments):
                    code, out, err = run_cli(
                        ["--config", str(path), "location", "set", *arguments]
                    )
                    self.assertEqual(code, 1)
                    self.assertEqual(out, "")
                    self.assertIn("error:", err)

    def test_location_auto_saves_automatic_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            save_config(path, manual_config())

            with patch(
                "auto_theme_scheduler.locations.windows_location",
                return_value=DetectedLocation(
                    latitude=24.1863,
                    longitude=115.6711,
                    accuracy_m=202.0,
                ),
            ):
                code, out, err = run_cli(
                    ["--config", str(path), "location", "auto"]
                )

            config = load_config(path)

        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        self.assertIn("location: Windows location", out)
        self.assertIn("solar times: computed for 2026-12-19", out)
        self.assertEqual(config.location, LocationConfig(mode="auto"))
        self.assertEqual(config.location_revision, 1)

    def test_location_auto_failure_keeps_the_existing_location(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            save_config(path, manual_config())

            with patch(
                "auto_theme_scheduler.locations.windows_location",
                side_effect=OSError("location service disabled"),
            ):
                code, out, err = run_cli(
                    ["--config", str(path), "location", "auto"]
                )

            config = load_config(path)

        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("location service disabled", err)
        self.assertEqual(config.location.mode, "manual")
        self.assertEqual(config.location.label, "北京")

    def test_location_changes_preserve_the_configured_backgrounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "config.json"
            light = root / "light.png"
            dark = root / "dark.png"
            light.touch()
            dark.touch()
            backgrounds = BackgroundConfig(light=str(light), dark=str(dark))
            save_config(
                path,
                ScheduleConfig(
                    location=manual_config().location,
                    backgrounds=backgrounds,
                ),
            )

            code, _out, err = run_cli(
                ["--config", str(path), "location", "set", "--city", "上海"]
            )
            self.assertEqual(code, 0, err)
            after_city = load_config(path)

            with patch(
                "auto_theme_scheduler.locations.windows_location",
                return_value=DetectedLocation(
                    latitude=24.1863,
                    longitude=115.6711,
                    accuracy_m=202.0,
                ),
            ):
                code, _out, err = run_cli(
                    ["--config", str(path), "location", "auto"]
                )
            self.assertEqual(code, 0, err)
            after_auto = load_config(path)

        self.assertEqual(after_city.backgrounds, backgrounds)
        self.assertEqual(after_auto.backgrounds, backgrounds)
        self.assertEqual(after_auto.location_revision, 2)
        self.assertEqual(after_auto.location.mode, "auto")

    def test_location_list_shows_built_in_cities(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"

            code, out, err = run_cli(
                ["--config", str(path), "location", "list"]
            )

        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        self.assertIn("北京", out)
        self.assertIn("39.9042", out)
        self.assertFalse(path.exists())

    def test_location_list_uses_utf8_when_piped(self):
        project_root = Path(__file__).resolve().parent.parent
        completed = subprocess.run(
            [
                sys.executable,
                str(project_root / "auto_theme.py"),
                "location",
                "list",
            ],
            capture_output=True,
            timeout=30,
        )

        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("北京", completed.stdout.decode("utf-8"))


class CliAutostartTests(unittest.TestCase):
    def test_enable_only_registers_startup_with_a_source_launcher(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            save_config(path, manual_config())
            launcher = path.parent / "auto_theme_startup.py"
            pythonw = Path("C:/Python/pythonw.exe")

            with (
                patch(
                    "auto_theme_scheduler.cli.pythonw_executable",
                    return_value=pythonw,
                ),
                patch(
                    "auto_theme_scheduler.cli.write_startup_command"
                ) as write_startup,
                patch("auto_theme_scheduler.cli.stop_daemon") as stop,
                patch("auto_theme_scheduler.cli.spawn_daemon") as spawn,
            ):
                code, out, err = run_cli(
                    ["--config", str(path), "autostart", "enable"]
                )

            self.assertTrue(launcher.exists())
            write_startup.assert_called_once_with(
                build_startup_command(pythonw, launcher, path)
            )
            stop.assert_not_called()
            spawn.assert_not_called()

        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        self.assertIn("startup: registered", out)
        self.assertIn("scheduler: unchanged", out)

    def test_enable_failure_does_not_leave_a_launcher_behind(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            save_config(path, manual_config())
            launcher = path.parent / "auto_theme_startup.py"

            with patch(
                "auto_theme_scheduler.cli.write_startup_command",
                side_effect=StartupError("access denied"),
            ):
                code, out, err = run_cli(
                    ["--config", str(path), "autostart", "enable"]
                )

            self.assertFalse(launcher.exists())

        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("error: access denied", err)

    def test_enable_rejects_an_invalid_config_before_writing_anything(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text("not json", encoding="utf-8")
            launcher = path.parent / "auto_theme_startup.py"

            with (
                patch(
                    "auto_theme_scheduler.cli.write_startup_command"
                ) as write_startup,
                patch(
                    "auto_theme_scheduler.cli.write_startup_launcher"
                ) as write_launcher,
            ):
                code, out, err = run_cli(
                    ["--config", str(path), "autostart", "enable"]
                )

            self.assertFalse(launcher.exists())
            write_startup.assert_not_called()
            write_launcher.assert_not_called()

        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("error:", err)

    def test_enable_in_a_frozen_build_registers_its_own_cli_entry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            save_config(path, manual_config())
            pythonw = Path("C:/Apps/AutoThemeScheduler.exe")

            with (
                patch.object(sys, "frozen", True, create=True),
                patch(
                    "auto_theme_scheduler.cli.pythonw_executable",
                    return_value=pythonw,
                ),
                patch(
                    "auto_theme_scheduler.cli.write_startup_command"
                ) as write_startup,
                patch(
                    "auto_theme_scheduler.cli.write_startup_launcher"
                ) as write_launcher,
            ):
                code, out, err = run_cli(
                    ["--config", str(path), "autostart", "enable"]
                )

            command = write_startup.call_args.args[0]
            self.assertIn("--cli", command)
            self.assertIn("--config", command)
            self.assertIn(str(path), command)
            write_launcher.assert_not_called()

        self.assertEqual(code, 0, err)
        self.assertIn("startup: registered", out)

    def test_disable_only_removes_the_entry_and_launcher(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            launcher = path.parent / "auto_theme_startup.py"
            launcher.write_text("# old launcher", encoding="utf-8")

            with (
                patch(
                    "auto_theme_scheduler.cli.remove_startup_command",
                    return_value=True,
                ) as remove_startup,
                patch("auto_theme_scheduler.cli.stop_daemon") as stop,
                patch("auto_theme_scheduler.cli.spawn_daemon") as spawn,
            ):
                code, out, err = run_cli(
                    ["--config", str(path), "autostart", "disable"]
                )

            remove_startup.assert_called_once_with()
            stop.assert_not_called()
            spawn.assert_not_called()
            self.assertFalse(launcher.exists())

        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        self.assertIn("startup: removed", out)
        self.assertIn("launcher: removed", out)
        self.assertIn("scheduler: unchanged", out)

    def test_disable_reports_missing_startup_items(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"

            with patch(
                "auto_theme_scheduler.cli.remove_startup_command",
                return_value=False,
            ):
                code, out, err = run_cli(
                    ["--config", str(path), "autostart", "disable"]
                )

        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        self.assertIn("startup: was not registered", out)
        self.assertIn("launcher: was not present", out)
        self.assertIn("scheduler: unchanged", out)


class CliStartTests(unittest.TestCase):
    def test_start_runs_the_scheduler_without_enabling_autostart(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            save_config(path, manual_config())
            launcher = path.parent / "auto_theme_startup.py"
            pythonw = Path("C:/Python/pythonw.exe")
            process = SimpleNamespace(pid=4321)

            with (
                patch(
                    "auto_theme_scheduler.cli.pythonw_executable",
                    return_value=pythonw,
                ),
                patch(
                    "auto_theme_scheduler.cli.read_startup_command",
                    return_value=None,
                ),
                patch(
                    "auto_theme_scheduler.cli.write_startup_command"
                ) as write_startup,
                patch(
                    "auto_theme_scheduler.cli.stop_daemon", return_value=False
                ) as stop,
                patch(
                    "auto_theme_scheduler.cli.spawn_daemon", return_value=process
                ) as spawn,
                patch(
                    "auto_theme_scheduler.cli._wait_until_running",
                    return_value=True,
                ),
            ):
                code, out, err = run_cli(["--config", str(path), "start"])

            spawn.assert_called_once_with(daemon_command(pythonw, launcher, path))
            write_startup.assert_not_called()
            stop.assert_called_once_with()
            self.assertTrue(launcher.exists())

        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        self.assertIn("startup: unchanged (not registered)", out)
        self.assertIn("scheduler: running (pid 4321)", out)

    def test_start_refreshes_an_existing_autostart_entry_for_this_program(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            save_config(path, manual_config())
            launcher = path.parent / "auto_theme_startup.py"
            pythonw = Path("C:/Python/pythonw.exe")
            process = SimpleNamespace(pid=4321)

            with (
                patch(
                    "auto_theme_scheduler.cli.pythonw_executable",
                    return_value=pythonw,
                ),
                patch(
                    "auto_theme_scheduler.cli.read_startup_command",
                    return_value="old command",
                ),
                patch(
                    "auto_theme_scheduler.cli.write_startup_command"
                ) as write_startup,
                patch(
                    "auto_theme_scheduler.cli.stop_daemon", return_value=True
                ),
                patch(
                    "auto_theme_scheduler.cli.spawn_daemon", return_value=process
                ),
                patch(
                    "auto_theme_scheduler.cli._wait_until_running",
                    return_value=True,
                ),
            ):
                code, out, err = run_cli(["--config", str(path), "start"])

            write_startup.assert_called_once_with(
                build_startup_command(pythonw, launcher, path)
            )

        self.assertEqual(code, 0, err)
        self.assertIn("stopped existing scheduler", out)
        self.assertIn("startup: refreshed", out)
        self.assertIn("scheduler: running (pid 4321)", out)

    def test_start_failure_keeps_an_existing_autostart_entry_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            save_config(path, manual_config())
            process = SimpleNamespace(pid=4321)

            with (
                patch(
                    "auto_theme_scheduler.cli.read_startup_command",
                    return_value="old command",
                ),
                patch(
                    "auto_theme_scheduler.cli.write_startup_command"
                ) as write_startup,
                patch(
                    "auto_theme_scheduler.cli.stop_daemon", return_value=False
                ),
                patch(
                    "auto_theme_scheduler.cli.spawn_daemon", return_value=process
                ),
                patch(
                    "auto_theme_scheduler.cli._wait_until_running",
                    return_value=False,
                ),
            ):
                code, out, err = run_cli(["--config", str(path), "start"])

            write_startup.assert_not_called()

        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("error:", err)
        self.assertIn("the scheduler process did not start", err)
        self.assertIn("auto-theme.log", err)


class GeneratedLauncherTests(unittest.TestCase):
    def test_generated_launcher_runs_status_through_its_package_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            config_path = tmp_path / "config.json"
            save_config(config_path, manual_config())
            launcher = tmp_path / "auto_theme_startup.py"
            package_root = Path(__file__).resolve().parent.parent
            write_startup_launcher(launcher, package_root)

            completed = subprocess.run(
                [sys.executable, str(launcher), "--config", str(config_path), "status"],
                capture_output=True,
                text=True,
                timeout=30,
            )

        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn(f"config: {config_path}", completed.stdout)
        self.assertIn("scheduled mode:", completed.stdout)
        self.assertIn("solar times:", completed.stdout)


if __name__ == "__main__":
    unittest.main()
