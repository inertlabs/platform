import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from django.test import TestCase

from helium.common.utils.datetimeutils import local_midnight_as_utc
from helium.planner.utils import homeworkutils


def _all_day_daily_series(tz, first_date):
    return {'completed': False, 'start': local_midnight_as_utc(first_date, tz),
            'end': local_midnight_as_utc(first_date + datetime.timedelta(days=1), tz), 'all_day': True,
            'show_end_time': False, 'recurrence_rule': 'FREQ=DAILY;COUNT=5', 'exception_dates': None}


class TestCaseHomeworkUtils(TestCase):
    def test_all_day_occurrence_is_overdue_once_its_local_day_ends_whatever_the_utc_date(self):
        for zone, now, expected in (
                ('Asia/Tokyo', datetime.datetime(2026, 3, 10, 15, 30, tzinfo=datetime.timezone.utc),
                 ['2026-03-08', '2026-03-09', '2026-03-10']),
                ('America/Los_Angeles', datetime.datetime(2026, 3, 11, 3, 0, tzinfo=datetime.timezone.utc),
                 ['2026-03-08', '2026-03-09'])):
            with self.subTest(zone=zone):
                # GIVEN
                tz = ZoneInfo(zone)
                series = _all_day_daily_series(tz, datetime.date(2026, 3, 8))

                # WHEN
                overdue_starts, _ = homeworkutils.split_occurrences_by_overdue(series, tz, now)

                # THEN
                self.assertEqual([start.astimezone(tz).date().isoformat() for start in overdue_starts], expected,
                                 'Mar 10 has ended at 00:30 Mar 11 in Tokyo, and is still today at 8 PM in '
                                 'Los Angeles')

    def test_timed_homework_is_not_overdue_at_the_instant_it_is_due(self):
        # GIVEN
        tz = ZoneInfo('Europe/Amsterdam')
        start = datetime.datetime(2026, 3, 10, 9, 0, tzinfo=datetime.timezone.utc)
        end = start + datetime.timedelta(hours=1)

        # WHEN
        at_due = homeworkutils.is_overdue(False, start, end, False, True, end, local_midnight_as_utc(
            datetime.date(2026, 3, 10), tz))
        after_due = homeworkutils.is_overdue(False, start, end, False, True, end + datetime.timedelta(microseconds=1),
                                             local_midnight_as_utc(datetime.date(2026, 3, 10), tz))

        # THEN
        self.assertFalse(at_due, 'due at its end, which has not passed yet')
        self.assertTrue(after_due)

    def test_all_day_homework_is_overdue_at_the_midnight_ending_its_day(self):
        # GIVEN
        tz = ZoneInfo('America/Los_Angeles')
        start = local_midnight_as_utc(datetime.date(2026, 3, 10), tz)
        end = local_midnight_as_utc(datetime.date(2026, 3, 11), tz)

        # WHEN
        overdue = homeworkutils.is_overdue(False, start, end, True, False, end, end)

        # THEN
        self.assertTrue(overdue, 'its day has ended at the midnight that is its end')

    def test_next_due_occurrence_is_todays_all_day_occurrence_just_after_local_midnight(self):
        # GIVEN
        tz = ZoneInfo('Asia/Tokyo')
        homework = SimpleNamespace(**_all_day_daily_series(tz, datetime.date(2026, 3, 8)))

        # WHEN
        next_due = homeworkutils.next_due_occurrence(
            homework, tz, datetime.datetime(2026, 3, 10, 15, 30, tzinfo=datetime.timezone.utc))

        # THEN
        self.assertEqual(next_due, local_midnight_as_utc(datetime.date(2026, 3, 11), tz),
                         'at 00:30 Mar 11 in Tokyo, Mar 10 is over though UTC is still Mar 10')
