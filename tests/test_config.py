import json
import tempfile
import unittest
from pathlib import Path

from auto_theme_scheduler.config import (
    LocationConfig,
    ScheduleConfig,
    load_config,
    parse_config,
    save_config,
)
from auto_theme_scheduler.errors import ConfigError


class ParseConfigTests(unittest.TestCase):
    def test_defaults_to_automatic_location(self):
        config = parse_config({})

        self.assertEqual(
            config,
            ScheduleConfig(
                location=LocationConfig(mode="auto"),
                check_interval_seconds=30,
            ),
        )

    def test_parses_a_manual_location_and_interval(self):
        config = parse_config(
            {
                "location": {
                    "mode": "manual",
                    "label": "  北京  ",
                    "latitude": 39.9042,
                    "longitude": 116.4074,
                },
                "check_interval_seconds": 60,
            }
        )

        self.assertEqual(config.location.mode, "manual")
        self.assertEqual(config.location.label, "北京")
        self.assertEqual(config.location.latitude, 39.9042)
        self.assertEqual(config.location.longitude, 116.4074)
        self.assertEqual(config.check_interval_seconds, 60)

    def test_manual_location_may_omit_the_label(self):
        config = parse_config(
            {
                "location": {
                    "mode": "manual",
                    "latitude": -33.8688,
                    "longitude": 151.2093,
                }
            }
        )

        self.assertEqual(config.location.label, "")
        self.assertEqual(config.location.latitude, -33.8688)

    def test_empty_location_object_means_automatic(self):
        self.assertEqual(
            parse_config({"location": {}}).location,
            LocationConfig(mode="auto"),
        )

    def test_rejects_non_object_root(self):
        for data in ([], "text", 3, None, True):
            with self.subTest(data=data):
                with self.assertRaises(ConfigError):
                    parse_config(data)

    def test_rejects_unknown_top_level_field(self):
        with self.assertRaisesRegex(ConfigError, "check_intervall"):
            parse_config({"check_intervall": 30})

    def test_rejects_unknown_location_field(self):
        with self.assertRaisesRegex(ConfigError, "latitude_deg"):
            parse_config({"location": {"mode": "auto", "latitude_deg": 39.9}})

    def test_rejects_non_object_location(self):
        for value in ([], "auto", 3, None, True):
            with self.subTest(value=value):
                with self.assertRaises(ConfigError):
                    parse_config({"location": value})

    def test_automatic_location_rejects_coordinates(self):
        for extra in (
            {"latitude": 39.9, "longitude": 116.4},
            {"latitude": 39.9},
            {"label": "北京"},
        ):
            with self.subTest(extra=extra):
                with self.assertRaises(ConfigError):
                    parse_config({"location": {"mode": "auto", **extra}})

    def test_manual_location_requires_both_coordinates(self):
        with self.assertRaisesRegex(ConfigError, "latitude"):
            parse_config({"location": {"mode": "manual", "longitude": 116.4}})
        with self.assertRaisesRegex(ConfigError, "longitude"):
            parse_config({"location": {"mode": "manual", "latitude": 39.9}})

    def test_rejects_bad_coordinates(self):
        cases = [
            ({"latitude": 90.0001, "longitude": 0}, "latitude"),
            ({"latitude": -90.0001, "longitude": 0}, "latitude"),
            ({"latitude": 0, "longitude": 180.0001}, "longitude"),
            ({"latitude": 0, "longitude": -180.0001}, "longitude"),
            ({"latitude": "39.9", "longitude": 116.4}, "latitude"),
            ({"latitude": True, "longitude": 116.4}, "latitude"),
            ({"latitude": 39.9, "longitude": float("nan")}, "longitude"),
            ({"latitude": float("inf"), "longitude": 116.4}, "latitude"),
        ]
        for coordinates, field in cases:
            with self.subTest(coordinates=coordinates):
                with self.assertRaisesRegex(ConfigError, field):
                    parse_config({"location": {"mode": "manual", **coordinates}})

    def test_accepts_coordinate_limits(self):
        config = parse_config(
            {"location": {"mode": "manual", "latitude": -90, "longitude": 180}}
        )

        self.assertEqual(config.location.latitude, -90.0)
        self.assertEqual(config.location.longitude, 180.0)

    def test_rejects_bad_label(self):
        bad_labels = [123, True, ["北京"], "x" * 81]
        for label in bad_labels:
            with self.subTest(label=label):
                with self.assertRaises(ConfigError):
                    parse_config(
                        {
                            "location": {
                                "mode": "manual",
                                "label": label,
                                "latitude": 39.9,
                                "longitude": 116.4,
                            }
                        }
                    )

    def test_rejects_legacy_fixed_time_fields_with_guidance(self):
        with self.assertRaisesRegex(ConfigError, "location"):
            parse_config({"light_start": "07:00", "dark_start": "19:00"})

    def test_rejects_bad_interval_values(self):
        for value in (0, 4, 3601, -30, "30", 30.0, True, None):
            with self.subTest(value=value):
                with self.assertRaises(ConfigError):
                    parse_config({"check_interval_seconds": value})

    def test_allows_interval_bounds(self):
        self.assertEqual(
            parse_config({"check_interval_seconds": 5}).check_interval_seconds, 5
        )
        self.assertEqual(
            parse_config({"check_interval_seconds": 3600}).check_interval_seconds,
            3600,
        )

    def test_parses_a_non_negative_location_revision(self):
        self.assertEqual(parse_config({"location_revision": 7}).location_revision, 7)

    def test_rejects_bad_location_revisions(self):
        for value in (-1, 1.5, "1", True, None):
            with self.subTest(value=value):
                with self.assertRaises(ConfigError):
                    parse_config({"location_revision": value})


class ConfigFileTests(unittest.TestCase):
    def test_load_creates_default_config_when_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "config.json"

            config = load_config(path)

            self.assertEqual(config, ScheduleConfig())
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(
                data,
                {
                    "location": {"mode": "auto"},
                    "check_interval_seconds": 30,
                    "location_revision": 0,
                },
            )

    def test_save_and_load_round_trip_manual_location(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            expected = ScheduleConfig(
                location=LocationConfig(
                    mode="manual",
                    label="北京",
                    latitude=39.9042,
                    longitude=116.4074,
                ),
                check_interval_seconds=45,
            )

            save_config(path, expected)
            actual = load_config(path)

            self.assertEqual(actual, expected)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(
                data["location"],
                {
                    "mode": "manual",
                    "label": "北京",
                    "latitude": 39.9042,
                    "longitude": 116.4074,
                },
            )

    def test_save_and_load_round_trip_automatic_location(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            expected = ScheduleConfig(
                location=LocationConfig(mode="auto"),
                check_interval_seconds=30,
            )

            save_config(path, expected)

            self.assertEqual(load_config(path), expected)

    def test_load_accepts_utf8_bom_written_by_windows_editors(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_bytes(
                b"\xef\xbb\xbf"
                + (
                    '{"location": {"mode": "manual", "label": "北京", '
                    '"latitude": 39.9, "longitude": 116.4}}'
                ).encode("utf-8")
            )

            config = load_config(path)

        self.assertEqual(config.location.label, "北京")
        self.assertEqual(config.location.latitude, 39.9)

    def test_load_reports_malformed_json_with_location(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text('{"location": {},}', encoding="utf-8")

            with self.assertRaises(ConfigError) as raised:
                load_config(path)

            self.assertIn("invalid JSON", str(raised.exception))
            self.assertIn("line 1", str(raised.exception))

    def test_load_rejects_non_finite_json_numbers(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(
                '{"location": {"mode": "manual", "latitude": NaN, "longitude": 0}}',
                encoding="utf-8",
            )

            with self.assertRaises(ConfigError):
                load_config(path)

    def test_load_rejects_directory_as_config_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ConfigError):
                load_config(Path(tmp))

    def test_save_reports_unwritable_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory_instead_of_file = Path(tmp) / "config.json"
            directory_instead_of_file.mkdir()

            with self.assertRaises(ConfigError):
                save_config(directory_instead_of_file, ScheduleConfig())

    def test_save_rejects_invalid_location_object(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            config = ScheduleConfig(
                location=LocationConfig(mode="manual", latitude=39.9)
            )

            with self.assertRaises(ConfigError):
                save_config(path, config)


if __name__ == "__main__":
    unittest.main()
