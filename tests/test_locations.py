import unittest
from datetime import datetime, timedelta, timezone

from auto_theme_scheduler.config import LocationConfig
from auto_theme_scheduler.errors import LocationError
from auto_theme_scheduler.locations import (
    DetectedLocation,
    ResolvedLocation,
    find_city,
    location_description,
    resolve_location,
)
from auto_theme_scheduler.schedule import (
    build_solar_schedule,
    describe_solar_schedule,
    schedule_description,
)

NOW = datetime(
    2026,
    12,
    19,
    18,
    30,
    tzinfo=timezone(timedelta(hours=8)),
)


class ResolveLocationTests(unittest.TestCase):
    def test_manual_location_uses_the_configured_coordinates(self):
        config = LocationConfig(
            mode="manual",
            label="北京",
            latitude=39.9042,
            longitude=116.4074,
        )

        resolved = resolve_location(config)

        self.assertEqual(
            resolved,
            ResolvedLocation(
                label="北京",
                latitude=39.9042,
                longitude=116.4074,
                source="manual",
            ),
        )

    def test_manual_location_without_label_uses_coordinates_as_label(self):
        config = LocationConfig(
            mode="manual",
            latitude=39.9042,
            longitude=116.4074,
        )

        self.assertEqual(resolve_location(config).label, "39.9042, 116.4074")

    def test_automatic_location_calls_the_probe_once(self):
        calls = []

        def probe():
            calls.append("called")
            return DetectedLocation(latitude=24.1863, longitude=115.6711, accuracy_m=202.0)

        resolved = resolve_location(LocationConfig(mode="auto"), probe=probe)

        self.assertEqual(calls, ["called"])
        self.assertEqual(resolved.label, "Windows location")
        self.assertEqual(resolved.latitude, 24.1863)
        self.assertEqual(resolved.longitude, 115.6711)
        self.assertEqual(resolved.source, "auto")
        self.assertEqual(resolved.accuracy_m, 202.0)

    def test_probe_failure_is_reported_as_location_error(self):
        def failing_probe():
            raise OSError("location service unavailable")

        with self.assertRaisesRegex(LocationError, "location service unavailable"):
            resolve_location(LocationConfig(mode="auto"), probe=failing_probe)

    def test_probe_rejecting_a_bad_coordinate_raises_location_error(self):
        def bad_probe():
            return DetectedLocation(latitude=91.0, longitude=0.0, accuracy_m=10.0)

        with self.assertRaisesRegex(LocationError, "latitude"):
            resolve_location(LocationConfig(mode="auto"), probe=bad_probe)


class CityTests(unittest.TestCase):
    def test_finds_a_city_by_chinese_name(self):
        city = find_city("北京")

        self.assertEqual(city.name, "北京")
        self.assertEqual(city.latitude, 39.9042)

    def test_finds_a_city_by_english_alias_ignoring_case(self):
        city = find_city("  beijing  ")

        self.assertEqual(city.name, "北京")

    def test_unknown_city_lists_the_command_to_show_supported_cities(self):
        with self.assertRaisesRegex(LocationError, "location list"):
            find_city("Atlantis")

    def test_empty_city_query_is_rejected(self):
        with self.assertRaises(LocationError):
            find_city("   ")


class SolarScheduleTests(unittest.TestCase):
    def test_builds_solar_times_for_the_resolved_location_and_detected_offset(self):
        calls = []

        def resolver(config):
            calls.append(config)
            return ResolvedLocation(
                label="北京",
                latitude=39.9042,
                longitude=116.4074,
                source="manual",
            )

        schedule = build_solar_schedule(
            LocationConfig(mode="auto"),
            NOW,
            resolver=resolver,
        )

        self.assertEqual(len(calls), 1)
        self.assertEqual(schedule.location.label, "北京")
        self.assertEqual(schedule.times.day, NOW.date())
        self.assertEqual(schedule.times.sunrise.strftime("%H:%M"), "07:31")
        self.assertEqual(schedule.times.sunset.strftime("%H:%M"), "16:51")

    def test_schedule_description_contains_local_light_window(self):
        schedule = build_solar_schedule(
            LocationConfig(
                mode="manual",
                label="北京",
                latitude=39.9042,
                longitude=116.4074,
            ),
            NOW,
            resolver=resolve_location,
        )

        text = schedule_description(schedule.times)

        self.assertIn("light 07:31", text)
        self.assertIn("16:51", text)
        self.assertIn("sunrise-sunset", text)

    def test_full_description_names_location_and_date(self):
        schedule = build_solar_schedule(
            LocationConfig(
                mode="manual",
                label="北京",
                latitude=39.9042,
                longitude=116.4074,
            ),
            NOW,
            resolver=resolve_location,
        )

        text = describe_solar_schedule(schedule)

        self.assertIn("北京", text)
        self.assertIn("2026-12-19", text)
        self.assertIn("39.9042", text)

    def test_location_description_includes_source(self):
        location = ResolvedLocation(
            label="北京",
            latitude=39.9042,
            longitude=116.4074,
            source="manual",
        )

        text = location_description(location)

        self.assertIn("北京", text)
        self.assertIn("manual", text)
        self.assertIn("39.9042", text)


if __name__ == "__main__":
    unittest.main()
