import json
import tempfile
import unittest
from pathlib import Path

from auto_theme_scheduler.config import (
    BackgroundConfig,
    ScheduleConfig,
    load_config,
    parse_config,
    save_config,
)
from auto_theme_scheduler.errors import ConfigError, WallpaperError
from auto_theme_scheduler.wallpaper import (
    WallpaperResult,
    apply_wallpaper,
    resolve_background_path,
    set_mode_background,
)


class ParseBackgroundTests(unittest.TestCase):
    def test_defaults_to_no_custom_backgrounds(self):
        config = parse_config({})

        self.assertEqual(config.backgrounds, BackgroundConfig())
        self.assertEqual(config.backgrounds.for_mode("light"), "")
        self.assertEqual(config.backgrounds.for_mode("dark"), "")

    def test_parses_absolute_image_paths_and_strips_whitespace(self):
        light = str(Path.cwd() / "pictures" / "morning.PNG")
        dark = str(Path.cwd() / "pictures" / "night.jpeg")

        config = parse_config(
            {
                "backgrounds": {
                    "light": f"  {light}  ",
                    "dark": dark,
                }
            }
        )

        self.assertEqual(
            config.backgrounds,
            BackgroundConfig(light=light, dark=dark),
        )
        self.assertEqual(config.backgrounds.for_mode("light"), light)
        self.assertEqual(config.backgrounds.for_mode("dark"), dark)

    def test_allows_only_one_mode_to_have_an_image(self):
        light = str(Path.cwd() / "morning.jpg")

        config = parse_config({"backgrounds": {"light": light}})

        self.assertEqual(config.backgrounds.light, light)
        self.assertEqual(config.backgrounds.dark, "")

    def test_rejects_unknown_background_mode(self):
        with self.assertRaisesRegex(ConfigError, "dusk"):
            parse_config({"backgrounds": {"dusk": "C:\\pics\\dusk.png"}})

    def test_rejects_non_object_backgrounds(self):
        for value in ([], "C:\\pics\\night.png", 3, None, True):
            with self.subTest(value=value):
                with self.assertRaises(ConfigError):
                    parse_config({"backgrounds": value})

    def test_rejects_non_string_background_paths(self):
        for value in (123, True, ["C:\\pics\\night.png"]):
            with self.subTest(value=value):
                with self.assertRaises(ConfigError):
                    parse_config({"backgrounds": {"dark": value}})

    def test_rejects_relative_and_unsupported_background_paths(self):
        cases = [
            ("pictures/night.png", "absolute"),
            ("C:\\pics\\night.gif", "must be a .bmp"),
            ("C:\\pics\\night", "must be a .bmp"),
        ]
        for path, expected in cases:
            with self.subTest(path=path):
                with self.assertRaisesRegex(ConfigError, expected):
                    parse_config({"backgrounds": {"dark": path}})

    def test_rejects_overlong_background_path(self):
        path = "C:\\" + "a" * 2000 + ".png"

        with self.assertRaisesRegex(ConfigError, "1024"):
            parse_config({"backgrounds": {"light": path}})


class BackgroundFileTests(unittest.TestCase):
    def test_default_config_file_omits_empty_backgrounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"

            load_config(path)
            data = json.loads(path.read_text(encoding="utf-8"))

        self.assertNotIn("backgrounds", data)

    def test_save_and_load_round_trip_backgrounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            light = root / "morning.png"
            dark = root / "night.jpg"
            light.touch()
            dark.touch()
            path = root / "config.json"
            expected = ScheduleConfig(
                backgrounds=BackgroundConfig(light=str(light), dark=str(dark))
            )

            save_config(path, expected)
            actual = load_config(path)
            data = json.loads(path.read_text(encoding="utf-8"))

        self.assertEqual(actual, expected)
        self.assertEqual(
            data["backgrounds"],
            {"light": str(light), "dark": str(dark)},
        )

    def test_clearing_both_backgrounds_removes_the_config_field(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            light = root / "morning.png"
            light.touch()
            path = root / "config.json"
            save_config(
                path,
                ScheduleConfig(backgrounds=BackgroundConfig(light=str(light))),
            )

            save_config(path, ScheduleConfig())
            data = json.loads(path.read_text(encoding="utf-8"))

        self.assertNotIn("backgrounds", data)


class FakeWallpaper:
    def __init__(self, current=""):
        self.current_path = current
        self.set_calls = []

    def current(self):
        return self.current_path

    def set(self, path):
        self.set_calls.append(path)
        self.current_path = path


class WallpaperTests(unittest.TestCase):
    def test_resolve_background_path_accepts_existing_supported_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "Morning.PNG"
            image.touch()

            resolved = resolve_background_path(f"  {image}  ")

        self.assertEqual(resolved.casefold(), str(image.resolve()).casefold())

    def test_resolve_background_path_rejects_missing_or_bad_extension(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.png"
            unsupported = Path(tmp) / "wallpaper.gif"
            unsupported.touch()

            with self.assertRaisesRegex(WallpaperError, "does not exist"):
                resolve_background_path(missing)
            with self.assertRaisesRegex(WallpaperError, "unsupported"):
                resolve_background_path(unsupported)

    def test_apply_wallpaper_changes_to_the_mode_specific_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            light = root / "light.png"
            dark = root / "dark.png"
            light.touch()
            dark.touch()
            wallpaper = FakeWallpaper("C:\\Windows\\old.png")
            backgrounds = BackgroundConfig(light=str(light), dark=str(dark))

            result = apply_wallpaper(wallpaper, "dark", backgrounds)

        self.assertEqual(
            result,
            WallpaperResult(
                mode="dark",
                path=str(dark.resolve()),
                changed=True,
                previous="C:\\Windows\\old.png",
            ),
        )
        self.assertEqual(wallpaper.set_calls, [str(dark.resolve())])

    def test_apply_wallpaper_is_a_noop_when_the_image_is_already_current(self):
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "light.png"
            image.touch()
            resolved = str(image.resolve())
            wallpaper = FakeWallpaper(resolved.upper())

            result = apply_wallpaper(
                wallpaper,
                "light",
                BackgroundConfig(light=str(image)),
            )

        self.assertFalse(result.changed)
        self.assertEqual(result.previous, resolved.upper())
        self.assertEqual(wallpaper.set_calls, [])

    def test_apply_wallpaper_leaves_the_desktop_alone_when_mode_is_unset(self):
        wallpaper = FakeWallpaper("C:\\Windows\\old.png")

        result = apply_wallpaper(
            wallpaper, "light", BackgroundConfig(dark="C:\\pics\\dark.png")
        )

        self.assertIsNone(result)
        self.assertEqual(wallpaper.set_calls, [])

    def test_set_mode_background_saves_without_touching_location_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "config.json"
            image = root / "night.jpg"
            image.touch()
            save_config(
                path,
                ScheduleConfig(
                    check_interval_seconds=45,
                    location_revision=3,
                ),
            )

            updated = set_mode_background(path, "dark", str(image))
            loaded = load_config(path)

        self.assertEqual(updated, loaded)
        self.assertEqual(loaded.backgrounds.dark, str(image.resolve()))
        self.assertEqual(loaded.backgrounds.light, "")
        self.assertEqual(loaded.check_interval_seconds, 45)
        self.assertEqual(loaded.location_revision, 3)

    def test_set_mode_background_rejects_a_missing_image_without_saving(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "config.json"
            save_config(path, ScheduleConfig())
            before = path.read_text(encoding="utf-8")

            with self.assertRaises(WallpaperError):
                set_mode_background(path, "light", str(root / "missing.png"))

            after = path.read_text(encoding="utf-8")

        self.assertEqual(before, after)

    def test_clear_mode_background_removes_only_that_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "config.json"
            light = root / "light.png"
            dark = root / "dark.png"
            light.touch()
            dark.touch()
            save_config(
                path,
                ScheduleConfig(
                    backgrounds=BackgroundConfig(
                        light=str(light), dark=str(dark)
                    )
                ),
            )

            updated = set_mode_background(path, "dark", "")
            loaded = load_config(path)

        self.assertEqual(loaded, updated)
        self.assertEqual(loaded.backgrounds.light, str(light.resolve()))
        self.assertEqual(loaded.backgrounds.dark, "")


if __name__ == "__main__":
    unittest.main()
