from __future__ import annotations

import tempfile
import time
import tkinter as tk
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from auto_theme_scheduler import gui
from auto_theme_scheduler.config import LocationConfig, ScheduleConfig, save_config
from auto_theme_scheduler.dashboard import DashboardController
from auto_theme_scheduler.locations import ResolvedLocation


def _make_root() -> tk.Tk:
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        raise unittest.SkipTest(f"Tk is unavailable: {exc}") from exc
    root.withdraw()
    return root


def _pump(root: tk.Tk, predicate, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        root.update()
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


class LocationDialogTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = _make_root()
        self.addCleanup(self.root.destroy)

    def _dialog(self) -> gui.LocationDialog:
        dialog = gui.LocationDialog(
            self.root, ScheduleConfig(location=LocationConfig())
        )
        self.root.update()
        return dialog

    def test_auto_location_returns_cli_arguments(self) -> None:
        dialog = self._dialog()
        dialog._apply()
        self.assertEqual(dialog.result, ["location", "auto"])

    def test_city_selection_returns_cli_arguments(self) -> None:
        dialog = self._dialog()
        dialog.mode.set("city")
        dialog.city_var.set("\u4e0a\u6d77")
        dialog._sync()
        self.root.update()
        self.assertEqual(str(dialog.city_box.cget("state")), "readonly")
        dialog._apply()
        self.assertEqual(
            dialog.result, ["location", "set", "--city", "\u4e0a\u6d77"]
        )

    def test_custom_coordinates_and_name_return_cli_arguments(self) -> None:
        dialog = self._dialog()
        dialog.mode.set("custom")
        dialog.lat_var.set("31.2304")
        dialog.lng_var.set("121.4737")
        dialog.label_var.set("Shanghai")
        dialog._sync()
        self.root.update()
        dialog._apply()
        self.assertEqual(
            dialog.result,
            [
                "location",
                "set",
                "--lat=31.2304",
                "--lng=121.4737",
                "--label=Shanghai",
            ],
        )

    def test_invalid_coordinates_show_an_error_and_keep_dialog_open(self) -> None:
        dialog = self._dialog()
        dialog.mode.set("custom")
        dialog.lat_var.set("91")
        dialog.lng_var.set("0")
        dialog._sync()
        self.root.update()
        with mock.patch.object(gui.messagebox, "showerror") as showerror:
            dialog._apply()
            showerror.assert_called_once()
        self.assertIsNone(dialog.result)
        self.assertTrue(dialog.winfo_exists())


class AppActionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = _make_root()
        self.addCleanup(self.root.destroy)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config_path = Path(self.tmp.name) / "config.json"
        save_config(
            self.config_path,
            ScheduleConfig(
                location=LocationConfig(
                    mode="manual",
                    label="Test",
                    latitude=39.9042,
                    longitude=116.4074,
                ),
                location_revision=1,
                check_interval_seconds=30,
            ),
        )
        self.now = datetime(
            2026, 12, 19, 12, 0, tzinfo=timezone(timedelta(hours=8))
        )
        self.running = False
        self.startup: str | None = None
        self.calls: list[tuple[Path, list[str]]] = []

    def _controller(self) -> DashboardController:
        return DashboardController(
            self.config_path,
            now_fn=lambda: self.now,
            resolver=lambda location: ResolvedLocation(
                label=location.label,
                latitude=location.latitude,
                longitude=location.longitude,
                source="manual",
            ),
            store_factory=lambda: SimpleNamespace(
                read=lambda: SimpleNamespace(mode="light")
            ),
            running_fn=lambda: self.running,
            startup_reader=lambda: self.startup,
        )

    def _fake_cli(self, config_path: Path, args):
        commands = list(args)
        self.calls.append((config_path, commands))
        action = commands[0]
        if action in ("start", "install"):
            self.running = True
        elif action in ("stop", "uninstall"):
            self.running = False
        if action == "install":
            self.startup = "fake startup"
        elif action == "uninstall":
            self.startup = None
        elif action == "autostart":
            self.startup = "fake startup" if commands[1] == "enable" else None
        return 0, f"fake-ok {' '.join(commands)}"

    def _app(self) -> gui.AutoThemeApp:
        patch = mock.patch.object(gui, "_capture_cli", self._fake_cli)
        patch.start()
        self.addCleanup(patch.stop)
        app = gui.AutoThemeApp(
            self.root, self.config_path, controller=self._controller()
        )
        self.addCleanup(app.shutdown)
        self.assertTrue(_pump(self.root, lambda: app.state is not None))
        self.assertTrue(
            _pump(self.root, lambda: app._busy_count == 0 and not app._refresh_inflight)
        )
        return app

    def _wait_for_call(self, app: gui.AutoThemeApp, expected: list[str]) -> None:
        self.assertTrue(
            _pump(
                self.root,
                lambda: len(self.calls) > 0
                and self.calls[-1][1] == expected
                and app._busy_count == 0
                and not app._refresh_inflight,
            ),
            f"timed out waiting for {expected}; calls={self.calls}",
        )
        self.assertEqual(self.calls[-1], (self.config_path, expected))

    def test_start_stop_apply_and_autostart_are_independent_actions(self) -> None:
        app = self._app()

        self.assertEqual(str(app.autostart_check.cget("text")), "开机自启动")
        self.assertFalse(app.autostart_var.get())
        self.assertFalse(app.start_button.instate(["disabled"]))
        self.assertTrue(app.stop_button.instate(["disabled"]))

        app._start()
        self._wait_for_call(app, ["start"])
        self.assertTrue(
            _pump(
                self.root,
                lambda: app.state is not None
                and app.state.daemon_running
                and app._busy_count == 0
                and not app._refresh_inflight,
            )
        )
        self.assertTrue(app.start_button.instate(["disabled"]))
        self.assertFalse(app.stop_button.instate(["disabled"]))
        self.assertFalse(app.state.startup_enabled)
        self.assertFalse(app.autostart_var.get())

        app._stop()
        self._wait_for_call(app, ["stop"])
        self.assertTrue(
            _pump(
                self.root,
                lambda: app.state is not None and not app.state.daemon_running,
            )
        )
        self.assertFalse(app.start_button.instate(["disabled"]))
        self.assertTrue(app.stop_button.instate(["disabled"]))

        app.autostart_var.set(True)
        app._toggle_autostart()
        self._wait_for_call(app, ["autostart", "enable"])
        self.assertTrue(
            _pump(
                self.root,
                lambda: app.state is not None
                and app.state.startup_enabled
                and app.autostart_var.get(),
            )
        )

        app.autostart_var.set(False)
        app._toggle_autostart()
        self._wait_for_call(app, ["autostart", "disable"])
        self.assertTrue(
            _pump(
                self.root,
                lambda: app.state is not None
                and not app.state.startup_enabled
                and not app.autostart_var.get(),
            )
        )

        app._apply_now()
        self._wait_for_call(app, ["apply"])

        self.assertEqual(
            [args for _, args in self.calls],
            [
                ["start"],
                ["stop"],
                ["autostart", "enable"],
                ["autostart", "disable"],
                ["apply"],
            ],
        )
        log = app.log_text.get("1.0", "end")
        self.assertIn("fake-ok start", log)
        self.assertIn("已按当前日程应用主题和背景。", log)

    def test_failed_autostart_toggle_restores_the_checkbox(self) -> None:
        app = self._app()

        def failing_cli(config_path: Path, args):
            self.calls.append((config_path, list(args)))
            return 1, "fake-denied"

        with (
            mock.patch.object(gui, "_capture_cli", failing_cli),
            mock.patch.object(gui.messagebox, "showerror") as showerror,
        ):
            app.autostart_var.set(True)
            app._toggle_autostart()
            self.assertTrue(
                _pump(
                    self.root,
                    lambda: len(self.calls) > 0 and app._busy_count == 0,
                )
            )

        self.assertEqual(self.calls[-1][1], ["autostart", "enable"])
        self.assertFalse(app.autostart_var.get())
        self.assertIsNotNone(app.state)
        self.assertFalse(app.state.startup_enabled)
        showerror.assert_called_once()


if __name__ == "__main__":
    unittest.main()
