import sys
import unittest
import uuid
from pathlib import Path

if sys.platform == "win32":
    import winreg

    from auto_theme_scheduler.errors import AlreadyRunningError, ThemeApplyError
    from auto_theme_scheduler.windows import (
        RegistryThemeStore,
        SingleInstance,
        StopEvent,
        ThemeSnapshot,
        apply_theme,
        is_daemon_running,
        signal_daemon_stop,
        stop_daemon,
    )


@unittest.skipUnless(sys.platform == "win32", "Windows-only integration")
class ThemeRegistryTests(unittest.TestCase):
    def setUp(self):
        self.subkey = f"Software\\AutoThemeSchedulerTest-{uuid.uuid4().hex}"
        self.store = RegistryThemeStore(subkey=self.subkey)

    def tearDown(self):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, self.subkey)
        except FileNotFoundError:
            pass

    def test_missing_key_reads_as_unknown(self):
        snapshot = self.store.read()

        self.assertIsNone(snapshot.apps_light)
        self.assertIsNone(snapshot.system_light)
        self.assertEqual(snapshot.mode, "unknown")
        self.assertFalse(snapshot.matches("light"))
        self.assertFalse(snapshot.matches("dark"))

    def test_write_sets_both_theme_values(self):
        self.store.write("light")
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.subkey) as key:
            self.assertEqual(winreg.QueryValueEx(key, "AppsUseLightTheme")[0], 1)
            self.assertEqual(winreg.QueryValueEx(key, "SystemUsesLightTheme")[0], 1)

        self.store.write("dark")
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.subkey) as key:
            self.assertEqual(winreg.QueryValueEx(key, "AppsUseLightTheme")[0], 0)
            self.assertEqual(winreg.QueryValueEx(key, "SystemUsesLightTheme")[0], 0)
        self.assertEqual(self.store.read().mode, "dark")

    def test_mixed_theme_is_not_treated_as_a_match(self):
        self.store.write("light")
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, self.subkey, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.SetValueEx(key, "SystemUsesLightTheme", 0, winreg.REG_DWORD, 0)

        snapshot = self.store.read()

        self.assertEqual(snapshot.mode, "mixed")
        self.assertFalse(snapshot.matches("light"))
        self.assertFalse(snapshot.matches("dark"))

    def test_apply_theme_broadcasts_only_when_something_changes(self):
        broadcasts = []

        first = apply_theme(
            self.store, "dark", broadcast=lambda: broadcasts.append("sent") or True
        )
        second = apply_theme(
            self.store, "dark", broadcast=lambda: broadcasts.append("sent") or True
        )

        self.assertTrue(first.changed)
        self.assertTrue(first.broadcast_ok)
        self.assertEqual(broadcasts, ["sent"])
        self.assertFalse(second.changed)
        self.assertEqual(broadcasts, ["sent"])
        self.assertEqual(self.store.read().mode, "dark")

    def test_apply_theme_reports_broadcast_failure_without_raising(self):
        result = apply_theme(self.store, "light", broadcast=lambda: False)

        self.assertTrue(result.changed)
        self.assertFalse(result.broadcast_ok)
        self.assertEqual(self.store.read().mode, "light")

    def test_apply_theme_fails_when_registry_write_does_not_stick(self):
        class StuckStore:
            def read(self):
                return ThemeSnapshot(None, None)

            def write(self, mode):
                return None

        with self.assertRaises(ThemeApplyError):
            apply_theme(StuckStore(), "light", broadcast=lambda: True)


@unittest.skipUnless(sys.platform == "win32", "Windows-only integration")
class ProcessControlTests(unittest.TestCase):
    def setUp(self):
        suffix = uuid.uuid4().hex
        self.mutex_name = f"Local\\AutoThemeSchedulerTest-{suffix}"
        self.event_name = f"Local\\AutoThemeSchedulerTestEvent-{suffix}"

    def test_second_instance_is_rejected_while_first_holds_mutex(self):
        with SingleInstance(self.mutex_name):
            self.assertTrue(is_daemon_running(self.mutex_name))
            with self.assertRaises(AlreadyRunningError):
                with SingleInstance(self.mutex_name):
                    pass
        self.assertFalse(is_daemon_running(self.mutex_name))

    def test_stop_event_wakes_waiter_and_disappears_after_close(self):
        with StopEvent(self.event_name) as event:
            self.assertFalse(event.wait(0.05))
            self.assertTrue(signal_daemon_stop(self.event_name))
            self.assertTrue(event.wait(2.0))

        self.assertFalse(signal_daemon_stop(self.event_name))

    def test_stop_daemon_returns_false_when_not_running(self):
        self.assertFalse(
            stop_daemon(
                timeout=0.5,
                mutex_name=self.mutex_name,
                stop_event_name=self.event_name,
            )
        )


if __name__ == "__main__":
    unittest.main()
