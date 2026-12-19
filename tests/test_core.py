import unittest
from datetime import date, datetime, time, timedelta, timezone

from auto_theme_scheduler.core import mode_for_solar_time, next_transition
from auto_theme_scheduler.solar import SolarTimes


def times(
    *,
    sunrise=time(7, 31, 1),
    sunset=time(16, 51, 31),
    polar=None,
):
    return SolarTimes(
        day=date(2026, 12, 19),
        sunrise=sunrise,
        sunset=sunset,
        solar_noon=time(12, 11, 17),
        polar=polar,
    )


def at(hour, minute, second=0):
    return datetime(2026, 12, 19, hour, minute, second)


class ModeForSolarTimeTests(unittest.TestCase):
    def test_light_starts_at_sunrise_and_dark_starts_at_sunset(self):
        schedule = times()

        self.assertEqual(mode_for_solar_time(at(7, 31, 0), schedule), "dark")
        self.assertEqual(mode_for_solar_time(at(7, 31, 1), schedule), "light")
        self.assertEqual(mode_for_solar_time(at(16, 51, 30), schedule), "light")
        self.assertEqual(mode_for_solar_time(at(16, 51, 31), schedule), "dark")

    def test_daytime_is_light_and_the_middle_of_night_is_dark(self):
        schedule = times()

        self.assertEqual(mode_for_solar_time(at(12, 0), schedule), "light")
        self.assertEqual(mode_for_solar_time(at(23, 59), schedule), "dark")
        self.assertEqual(mode_for_solar_time(at(0, 0), schedule), "dark")

    def test_polar_day_is_always_light(self):
        schedule = times(sunrise=None, sunset=None, polar="day")

        self.assertEqual(mode_for_solar_time(at(0, 0), schedule), "light")
        self.assertEqual(mode_for_solar_time(at(15, 0), schedule), "light")

    def test_polar_night_is_always_dark(self):
        schedule = times(sunrise=None, sunset=None, polar="night")

        self.assertEqual(mode_for_solar_time(at(12, 0), schedule), "dark")
        self.assertEqual(mode_for_solar_time(at(23, 0), schedule), "dark")


class NextTransitionTests(unittest.TestCase):
    def test_returns_sunset_later_the_same_day(self):
        schedule = times()

        self.assertEqual(
            next_transition(at(12, 30), schedule),
            datetime(2026, 12, 19, 16, 51, 31),
        )

    def test_returns_sunrise_later_the_same_day(self):
        schedule = times()

        self.assertEqual(
            next_transition(at(5, 0), schedule),
            datetime(2026, 12, 19, 7, 31, 1),
        )

    def test_rolls_over_to_tomorrows_sunrise_after_sunset(self):
        schedule = times()

        self.assertEqual(
            next_transition(at(16, 51, 31), schedule),
            datetime(2026, 12, 20, 7, 31, 1),
        )
        self.assertEqual(
            next_transition(at(23, 0), schedule),
            datetime(2026, 12, 20, 7, 31, 1),
        )

    def test_microseconds_before_sunrise_still_select_sunrise(self):
        schedule = times()

        self.assertEqual(
            next_transition(datetime(2026, 12, 19, 7, 31, 0, 500000), schedule),
            datetime(2026, 12, 19, 7, 31, 1),
        )

    def test_preserves_the_timezone_of_now(self):
        schedule = times()
        now = datetime(
            2026,
            12,
            19,
            12,
            0,
            tzinfo=timezone(timedelta(hours=8)),
        )

        self.assertEqual(
            next_transition(now, schedule),
            datetime(
                2026,
                12,
                19,
                16,
                51,
                31,
                tzinfo=timezone(timedelta(hours=8)),
            ),
        )

    def test_polar_days_have_no_transition(self):
        self.assertIsNone(
            next_transition(at(12, 0), times(sunrise=None, sunset=None, polar="day"))
        )
        self.assertIsNone(
            next_transition(at(12, 0), times(sunrise=None, sunset=None, polar="night"))
        )


if __name__ == "__main__":
    unittest.main()
