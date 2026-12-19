import unittest
from datetime import date, datetime, time, timedelta, timezone

from auto_theme_scheduler.solar import (
    SolarTimes,
    local_utc_offset_minutes,
    solar_times,
)


def seconds(value: time) -> int:
    return value.hour * 3600 + value.minute * 60 + value.second


class SolarTimesTests(unittest.TestCase):
    def assert_time_close(self, actual, expected, tolerance_seconds=90):
        self.assertIsNotNone(actual)
        difference = abs(seconds(actual) - seconds(expected))
        self.assertLessEqual(
            difference,
            tolerance_seconds,
            f"{actual} differs from {expected} by {difference}s",
        )

    def test_beijing_winter_matches_noaa_reference(self):
        times = solar_times(
            date(2026, 12, 19),
            latitude=39.9042,
            longitude=116.4074,
            utc_offset_minutes=480,
        )

        self.assertEqual(times.day, date(2026, 12, 19))
        self.assertIsNone(times.polar)
        self.assert_time_close(times.sunrise, time(7, 31, 1))
        self.assert_time_close(times.sunset, time(16, 51, 31))
        self.assert_time_close(times.solar_noon, time(12, 11, 17))
        self.assertLess(times.sunrise, times.sunset)

    def test_beijing_summer_matches_noaa_reference(self):
        times = solar_times(
            date(2026, 6, 21),
            latitude=39.9042,
            longitude=116.4074,
            utc_offset_minutes=480,
        )

        self.assertIsNone(times.polar)
        self.assert_time_close(times.sunrise, time(4, 45, 59))
        self.assert_time_close(times.sunset, time(19, 46, 14))
        self.assert_time_close(times.solar_noon, time(12, 16, 7))

    def test_new_york_spring_matches_noaa_reference(self):
        times = solar_times(
            date(2026, 3, 20),
            latitude=40.7128,
            longitude=-74.0060,
            utc_offset_minutes=-240,
        )

        self.assertIsNone(times.polar)
        self.assert_time_close(times.sunrise, time(6, 58, 56))
        self.assert_time_close(times.sunset, time(19, 7, 52))
        self.assert_time_close(times.solar_noon, time(13, 3, 24))

    def test_sydney_summer_matches_noaa_reference(self):
        times = solar_times(
            date(2026, 12, 19),
            latitude=-33.8688,
            longitude=151.2093,
            utc_offset_minutes=660,
        )

        self.assertIsNone(times.polar)
        self.assert_time_close(times.sunrise, time(5, 39, 52))
        self.assert_time_close(times.sunset, time(20, 4, 10))

    def test_tromso_winter_is_polar_night(self):
        times = solar_times(
            date(2026, 12, 19),
            latitude=69.6492,
            longitude=18.9553,
            utc_offset_minutes=60,
        )

        self.assertEqual(times.polar, "night")
        self.assertIsNone(times.sunrise)
        self.assertIsNone(times.sunset)

    def test_tromso_summer_is_polar_day(self):
        times = solar_times(
            date(2026, 6, 21),
            latitude=69.6492,
            longitude=18.9553,
            utc_offset_minutes=120,
        )

        self.assertEqual(times.polar, "day")
        self.assertIsNone(times.sunrise)
        self.assertIsNone(times.sunset)

    def test_equator_has_nearly_twelve_hours_of_daylight(self):
        times = solar_times(
            date(2026, 3, 20),
            latitude=0.0,
            longitude=0.0,
            utc_offset_minutes=0,
        )

        self.assertIsNone(times.polar)
        self.assert_time_close(times.sunrise, time(6, 4, 6), tolerance_seconds=180)
        self.assert_time_close(times.sunset, time(18, 10, 46), tolerance_seconds=180)


class LocalOffsetTests(unittest.TestCase):
    def test_uses_the_offset_of_an_aware_datetime(self):
        now = datetime(
            2026,
            12,
            19,
            18,
            30,
            tzinfo=timezone(timedelta(hours=8)),
        )

        self.assertEqual(local_utc_offset_minutes(now), 480)


if __name__ == "__main__":
    unittest.main()
