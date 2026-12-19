import sys
import tempfile
import unittest
import uuid
from pathlib import Path

if sys.platform == "win32":
    import winreg

    from auto_theme_scheduler.startup import (
        build_startup_command,
        daemon_command,
        pythonw_executable,
        read_startup_command,
        remove_startup_command,
        write_startup_command,
        write_startup_launcher,
    )


@unittest.skipUnless(sys.platform == "win32", "Windows-only integration")
class StartupCommandTests(unittest.TestCase):
    def test_daemon_command_keeps_each_argument_separate(self):
        parts = daemon_command(
            Path(r"C:\Python\pythonw.exe"),
            Path(r"C:\My App\startup.py"),
            Path(r"C:\My Data\config.json"),
        )

        self.assertEqual(
            parts,
            [
                r"C:\Python\pythonw.exe",
                r"C:\My App\startup.py",
                "--config",
                r"C:\My Data\config.json",
                "run",
            ],
        )

    def test_build_startup_command_quotes_paths_with_spaces(self):
        command = build_startup_command(
            Path(r"C:\Python\pythonw.exe"),
            Path(r"C:\My App\startup.py"),
            Path(r"C:\My Data\config.json"),
        )

        self.assertIn('"C:\\My App\\startup.py"', command)
        self.assertIn(" --config ", command)
        self.assertIn('"C:\\My Data\\config.json"', command)
        self.assertTrue(command.endswith(" run"))

    def test_pythonw_is_an_existing_absolute_path(self):
        executable = pythonw_executable()

        self.assertTrue(executable.is_absolute())
        self.assertTrue(executable.exists())

    def test_generated_launcher_imports_package_from_given_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            launcher = Path(tmp) / "auto_theme_startup.py"
            package_root = Path(__file__).resolve().parents[1]

            write_startup_launcher(launcher, package_root)
            content = launcher.read_text(encoding="utf-8")

        self.assertIn(f"sys.path.insert(0, {str(package_root)!r})", content)
        self.assertIn("from auto_theme_scheduler.cli import main", content)


@unittest.skipUnless(sys.platform == "win32", "Windows-only integration")
class StartupRegistryTests(unittest.TestCase):
    def setUp(self):
        self.run_key_path = f"Software\\AutoThemeSchedulerTest-{uuid.uuid4().hex}"

    def tearDown(self):
        try:
            remove_startup_command(run_key_path=self.run_key_path)
        except OSError:
            pass
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, self.run_key_path)
        except FileNotFoundError:
            pass

    def test_missing_startup_value_reads_as_none(self):
        self.assertIsNone(read_startup_command(run_key_path=self.run_key_path))

    def test_write_read_remove_round_trip(self):
        command = r'"C:\Python\pythonw.exe" "C:\My App\startup.py" --config "C:\cfg.json" run'

        write_startup_command(command, run_key_path=self.run_key_path)
        self.assertEqual(read_startup_command(run_key_path=self.run_key_path), command)

        self.assertTrue(remove_startup_command(run_key_path=self.run_key_path))
        self.assertIsNone(read_startup_command(run_key_path=self.run_key_path))
        self.assertFalse(remove_startup_command(run_key_path=self.run_key_path))

    def test_write_overwrites_previous_command(self):
        write_startup_command("old command", run_key_path=self.run_key_path)
        write_startup_command("new command", run_key_path=self.run_key_path)

        self.assertEqual(read_startup_command(run_key_path=self.run_key_path), "new command")


if __name__ == "__main__":
    unittest.main()
