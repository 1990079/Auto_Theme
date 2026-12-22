import unittest
from unittest import mock

import app_entry


class AppEntryTests(unittest.TestCase):
    def test_cli_flag_routes_to_the_command_line(self):
        with mock.patch.object(app_entry, "cli_main", return_value=7) as cli:
            with mock.patch.object(app_entry, "gui_main") as gui:
                code = app_entry.run(["--config", "cfg.json", "--cli", "status"])

        self.assertEqual(code, 7)
        cli.assert_called_once_with(["--config", "cfg.json", "status"])
        gui.assert_not_called()

    def test_without_flag_the_window_is_opened(self):
        with mock.patch.object(app_entry, "cli_main") as cli:
            with mock.patch.object(app_entry, "gui_main", return_value=0) as gui:
                code = app_entry.run(["--config", "cfg.json"])

        self.assertEqual(code, 0)
        gui.assert_called_once_with(["--config", "cfg.json"])
        cli.assert_not_called()


if __name__ == "__main__":
    unittest.main()
