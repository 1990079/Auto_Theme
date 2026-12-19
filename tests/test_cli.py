import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from auto_theme_scheduler.cli import main
from auto_theme_scheduler.config import (
    LocationConfig,
    ScheduleConfig,
    load_config,
    save_config,
)
from auto_theme_scheduler.locations import DetectedLocation
from auto_theme_scheduler.startup import write_startup_launcher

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
