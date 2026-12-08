import datetime
import itertools
from zoneinfo import ZoneInfo

from django.test import TestCase
from django.utils import timezone, translation

from helium.auth.models import UserSettings
from helium.common import enums, limits
from helium.common.utils.datetimeutils import event_in_range, expand_recurrence, format_date, format_date_time, \
    format_date_time_range, format_short_time, format_time, format_weekday, local_midnight_as_utc, occurrence_end, \
    reanchor_recurrence_rule, shift_datetime_to_date, shift_exception_dates, shifted_series_bounds


class TestCaseDateTimeUtils(TestCase):
    def setUp(self):
        self.friday_afternoon = datetime.datetime(2026, 9, 4, 15, 5)
        self.friday_on_the_hour = datetime.datetime(2026, 9, 4, 15, 0)
        self.just_after_midnight = datetime.datetime(2026, 9, 4, 0, 5)
        self.us_settings = UserSettings()
        self.european_settings = UserSettings(date_format=enums.DMY, time_format=enums.TWENTY_FOUR_HOUR)

    def test_format_date_month_first(self):
        self.assertEqual(format_date(self.friday_afternoon, self.us_settings), 'Fri, Sep 4')

    def test_format_date_day_first(self):
        self.assertEqual(format_date(self.friday_afternoon, self.european_settings), 'Fri, 4 Sep')

    def test_format_time_twelve_hour_has_no_leading_zero(self):
        self.assertEqual(format_time(self.friday_afternoon, self.us_settings), '3:05 PM')
        self.assertEqual(format_time(self.just_after_midnight, self.us_settings), '12:05 AM')

    def test_format_time_twenty_four_hour_keeps_leading_zero(self):
        self.assertEqual(format_time(self.friday_afternoon, self.european_settings), '15:05')
        self.assertEqual(format_time(self.just_after_midnight, self.european_settings), '00:05')

    def test_format_time_omits_zero_minutes_only_on_twelve_hour_clock(self):
        self.assertEqual(format_time(self.friday_on_the_hour, self.us_settings, omit_zero_minutes=True), '3 PM')
        self.assertEqual(format_time(self.friday_on_the_hour, self.european_settings, omit_zero_minutes=True),
                         '15:00')

    def test_format_date_time(self):
        self.assertEqual(format_date_time(self.friday_afternoon, self.us_settings), 'Fri, Sep 4 at 3:05 PM')
        self.assertEqual(format_date_time(self.friday_afternoon, self.european_settings), 'Fri, 4 Sep at 15:05')

    def test_format_short_time(self):
        self.assertEqual(format_short_time(self.friday_on_the_hour, self.us_settings), 'Fri, 3 PM')
        self.assertEqual(format_short_time(self.friday_afternoon, self.us_settings), 'Fri, 3:05 PM')
        self.assertEqual(format_short_time(self.friday_on_the_hour, self.european_settings), 'Fri, 15:00')

    def test_format_date_time_range(self):
        saturday_morning = datetime.datetime(2026, 9, 5, 1, 0)
        self.assertEqual(format_date_time_range(self.friday_afternoon, self.friday_afternoon.replace(hour=16),
                                                self.us_settings), 'Fri, Sep 4 at 3:05 PM to 4:05 PM')
        self.assertEqual(format_date_time_range(self.friday_afternoon, saturday_morning, self.european_settings),
                         'Fri, 4 Sep at 15:05 to Sat, 5 Sep at 01:00')
        self.assertEqual(format_date_time_range(self.friday_afternoon, datetime.datetime(2026, 9, 7), self.us_settings,
                                                all_day=True), 'Fri, Sep 4 to Sun, Sep 6')

    def test_format_names_follow_the_active_language(self):
        with translation.override('es'):
            self.assertEqual(format_weekday(self.friday_afternoon), 'vie')
            self.assertEqual(format_date(self.friday_afternoon, self.us_settings), 'vie, sept 4')
            self.assertEqual(format_date(self.friday_afternoon, self.european_settings), 'vie, 4 sept')
            self.assertEqual(format_time(self.friday_afternoon, self.us_settings), '3:05 p.\u202fm.')
            self.assertEqual(format_time(self.friday_on_the_hour, self.us_settings, omit_zero_minutes=True),
                             '3 p.\u202fm.')
            self.assertEqual(format_time(self.friday_afternoon, self.european_settings), '15:05')
            self.assertEqual(format_short_time(self.friday_afternoon, self.european_settings), 'vie, 15:05')


class TestCaseExpandRecurrence(TestCase):
    def test_weekly_series_keeps_its_wall_clock_across_dst(self):
        for zone in ('Europe/Amsterdam', 'America/Los_Angeles'):
            with self.subTest(zone=zone):
                # GIVEN
                tz = ZoneInfo(zone)
                start = datetime.datetime(2026, 10, 19, 9, 0, tzinfo=tz)

                # WHEN
                occurrences = list(itertools.islice(
                    expand_recurrence('FREQ=WEEKLY;BYDAY=MO', start, start + datetime.timedelta(hours=1), tz), 4))

                # THEN
                self.assertEqual([(s.astimezone(tz).date(), s.astimezone(tz).hour) for s, _ in occurrences],
                                 [(datetime.date(2026, 10, 19), 9), (datetime.date(2026, 10, 26), 9),
                                  (datetime.date(2026, 11, 2), 9), (datetime.date(2026, 11, 9), 9)])
                self.assertTrue(all(e - s == datetime.timedelta(hours=1) for s, e in occurrences))
                self.assertTrue(all(s.tzinfo == datetime.timezone.utc for s, _ in occurrences))

    def test_all_day_series_spans_local_midnights_across_dst(self):
        # GIVEN
        tz = ZoneInfo('Europe/Amsterdam')
        start = local_midnight_as_utc(datetime.date(2026, 10, 24), tz)
        end = local_midnight_as_utc(datetime.date(2026, 10, 26), tz)

        # WHEN
        occurrences = list(itertools.islice(expand_recurrence('FREQ=DAILY', start, end, tz, all_day=True), 3))

        # THEN
        self.assertEqual(occurrences, [
            (local_midnight_as_utc(datetime.date(2026, 10, 24), tz),
             local_midnight_as_utc(datetime.date(2026, 10, 26), tz)),
            (local_midnight_as_utc(datetime.date(2026, 10, 25), tz),
             local_midnight_as_utc(datetime.date(2026, 10, 27), tz)),
            (local_midnight_as_utc(datetime.date(2026, 10, 26), tz),
             local_midnight_as_utc(datetime.date(2026, 10, 28), tz)),
        ])
        self.assertEqual(occurrences[1][1] - occurrences[1][0], datetime.timedelta(hours=49))

    def test_exception_skips_the_occurrence_on_its_local_date(self):
        for zone, exception in (('Pacific/Auckland', '2026-09-07T20:00:00Z'),
                                ('America/Los_Angeles', '2026-09-08T23:00:00Z')):
            with self.subTest(zone=zone):
                # GIVEN
                tz = ZoneInfo(zone)
                start = datetime.datetime(2026, 9, 1, 8, 0, tzinfo=tz)

                # WHEN
                dates = [s.astimezone(tz).date() for s, _ in itertools.islice(
                    expand_recurrence('FREQ=DAILY', start, start, tz, exception_dates=[exception]), 9)]

                # THEN
                self.assertNotIn(datetime.date(2026, 9, 8), dates)
                self.assertEqual(dates[6:8], [datetime.date(2026, 9, 7), datetime.date(2026, 9, 9)])

    def test_a_local_time_dst_skips_moves_forward_with_or_without_a_utc_until(self):
        # GIVEN
        tz = ZoneInfo('America/Los_Angeles')
        start = datetime.datetime(2026, 3, 7, 2, 30, tzinfo=tz)
        for rule in ('FREQ=DAILY;COUNT=3', 'FREQ=DAILY;UNTIL=20260310T000000Z'):
            with self.subTest(rule=rule):
                # WHEN
                starts = [s for s, _ in expand_recurrence(rule, start, start + datetime.timedelta(hours=1), tz)]

                # THEN
                self.assertEqual(starts, [datetime.datetime(2026, 3, 7, 10, 30, tzinfo=datetime.timezone.utc),
                                          datetime.datetime(2026, 3, 8, 10, 30, tzinfo=datetime.timezone.utc),
                                          datetime.datetime(2026, 3, 9, 9, 30, tzinfo=datetime.timezone.utc)],
                                 '2:30 AM doesn\'t exist on Mar 8, so that occurrence is at 3:30 AM PDT')

    def test_a_local_time_dst_repeats_occurs_once_at_its_first_instance(self):
        # GIVEN
        tz = ZoneInfo('America/Los_Angeles')
        start = datetime.datetime(2026, 10, 31, 1, 30, tzinfo=tz)

        # WHEN
        starts = [s for s, _ in expand_recurrence('FREQ=DAILY;COUNT=3', start, start + datetime.timedelta(hours=1),
                                                  tz)]

        # THEN
        self.assertEqual(starts, [datetime.datetime(2026, 10, 31, 8, 30, tzinfo=datetime.timezone.utc),
                                  datetime.datetime(2026, 11, 1, 8, 30, tzinfo=datetime.timezone.utc),
                                  datetime.datetime(2026, 11, 2, 9, 30, tzinfo=datetime.timezone.utc)],
                         '1:30 AM happens twice on Nov 1; the occurrence is the first, still on PDT')

    def test_date_only_until_includes_the_whole_local_day_for_a_timed_series(self):
        # GIVEN
        tz = ZoneInfo('America/Los_Angeles')
        start = datetime.datetime(2026, 9, 1, 21, 30, tzinfo=tz)

        # WHEN
        occurrences = list(expand_recurrence('FREQ=DAILY;UNTIL=20260903', start, start, tz))

        # THEN
        self.assertEqual([s.astimezone(tz).date() for s, _ in occurrences],
                         [datetime.date(2026, 9, 1), datetime.date(2026, 9, 2), datetime.date(2026, 9, 3)])

    def test_utc_until_is_compared_as_an_instant(self):
        # GIVEN
        tz = ZoneInfo('Europe/Amsterdam')
        start = datetime.datetime(2026, 9, 1, 9, 0, tzinfo=tz)

        # WHEN
        occurrences = list(expand_recurrence('FREQ=DAILY;UNTIL=20260903T065959Z', start, start, tz))

        # THEN
        self.assertEqual([s.astimezone(tz).date() for s, _ in occurrences],
                         [datetime.date(2026, 9, 1), datetime.date(2026, 9, 2)])

    def test_not_before_drops_earlier_occurrences(self):
        # GIVEN
        tz = ZoneInfo('Europe/Amsterdam')
        start = datetime.datetime(2026, 9, 1, 9, 0, tzinfo=tz)
        not_before = datetime.datetime(2026, 9, 3, 9, 0, tzinfo=tz)

        # WHEN
        first = next(expand_recurrence('FREQ=DAILY', start, start, tz, not_before=not_before))

        # THEN
        self.assertEqual(first[0], not_before.astimezone(datetime.timezone.utc))

    def test_rule_that_never_produces_a_date_yields_nothing(self):
        # GIVEN
        tz = ZoneInfo('America/Los_Angeles')
        start = datetime.datetime(2026, 9, 1, 9, 0, tzinfo=tz)

        # WHEN
        occurrences = list(expand_recurrence('FREQ=DAILY;BYMONTH=2;BYMONTHDAY=30', start, start, tz))

        # THEN
        self.assertEqual(occurrences, [])

    def test_endless_series_stops_at_the_horizon(self):
        # GIVEN
        tz = ZoneInfo('America/Chicago')
        start = timezone.now() - datetime.timedelta(days=1)

        # WHEN
        occurrences = list(expand_recurrence('FREQ=YEARLY', start, start, tz))

        # THEN
        self.assertEqual(len(occurrences), limits.RECURRENCE_HORIZON_YEARS + 1)

    def test_occurrence_past_the_horizon_is_not_found(self):
        # GIVEN
        tz = ZoneInfo('America/Chicago')
        start = timezone.now()
        not_before = datetime.datetime(9999, 1, 1, tzinfo=datetime.timezone.utc)

        # WHEN
        first = next(expand_recurrence('FREQ=DAILY', start, start, tz, not_before=not_before), None)

        # THEN
        self.assertIsNone(first)


class _RangeItem:
    def __init__(self, start, end, recurrence_rule=None, exception_dates=None, all_day=False):
        self.pk = 1
        self.start = start
        self.end = end
        self.recurrence_rule = recurrence_rule
        self.exception_dates = exception_dates
        self.all_day = all_day


class TestCaseEventInRange(TestCase):
    def test_range_ends_are_inclusive_for_an_all_day_item_on_the_adjacent_day(self):
        # GIVEN
        tz = ZoneInfo('America/Los_Angeles')
        item = _RangeItem(local_midnight_as_utc(datetime.date(2026, 3, 9), tz),
                          local_midnight_as_utc(datetime.date(2026, 3, 10), tz), all_day=True)

        # WHEN
        after = event_in_range(item, local_midnight_as_utc(datetime.date(2026, 3, 10), tz),
                               local_midnight_as_utc(datetime.date(2026, 3, 11), tz))
        before = event_in_range(item, local_midnight_as_utc(datetime.date(2026, 3, 8), tz),
                                local_midnight_as_utc(datetime.date(2026, 3, 9), tz))

        # THEN
        self.assertTrue(after, 'its end, the midnight starting the range, is in the inclusive range')
        self.assertTrue(before, 'its start, the midnight ending the range, is in the inclusive range')

    def test_multi_day_all_day_series_straddling_the_range_start_across_dst_is_in_range(self):
        # GIVEN
        tz = ZoneInfo('Europe/Amsterdam')
        series = _RangeItem(local_midnight_as_utc(datetime.date(2026, 10, 2), tz),
                            local_midnight_as_utc(datetime.date(2026, 10, 5), tz),
                            recurrence_rule='FREQ=WEEKLY;BYDAY=FR', all_day=True)

        # WHEN
        in_range = event_in_range(series, datetime.datetime(2026, 10, 25, 22, 30, tzinfo=datetime.timezone.utc),
                                  datetime.datetime(2026, 10, 25, 22, 45, tzinfo=datetime.timezone.utc), tz)

        # THEN
        self.assertTrue(in_range, 'the Oct 23-25 occurrence spans 73 hours, an hour longer than the first, '
                                  'as Oct 25 has 25 hours')

    def test_repeating_item_whose_only_occurrence_in_range_is_excepted_is_out_of_range(self):
        # GIVEN
        tz = ZoneInfo('Asia/Tokyo')
        start = datetime.datetime(2026, 9, 7, 9, 0, tzinfo=tz)
        series = _RangeItem(start, start + datetime.timedelta(hours=1), recurrence_rule='FREQ=WEEKLY;BYDAY=MO',
                            exception_dates=['2026-09-14T00:00:00Z'])

        # WHEN
        in_range = event_in_range(series, datetime.datetime(2026, 9, 13, tzinfo=datetime.timezone.utc),
                                  datetime.datetime(2026, 9, 15, tzinfo=datetime.timezone.utc), tz)

        # THEN
        self.assertFalse(in_range)


class TestCaseOccurrenceEnd(TestCase):
    def test_timed_occurrence_keeps_the_first_occurrence_duration(self):
        # GIVEN
        tz = ZoneInfo('Europe/Amsterdam')
        first_start = datetime.datetime(2026, 10, 19, 9, 0, tzinfo=tz)
        occurrence_start = datetime.datetime(2026, 10, 26, 9, 0, tzinfo=tz)

        # WHEN
        end = occurrence_end(first_start, first_start + datetime.timedelta(minutes=90), occurrence_start, tz)

        # THEN
        self.assertEqual(end, (occurrence_start + datetime.timedelta(minutes=90)).astimezone(datetime.timezone.utc))

    def test_all_day_occurrence_keeps_its_span_of_dates_across_dst(self):
        # GIVEN
        tz = ZoneInfo('America/Los_Angeles')
        first_start = local_midnight_as_utc(datetime.date(2026, 10, 31), tz)
        first_end = local_midnight_as_utc(datetime.date(2026, 11, 1), tz)

        # WHEN
        end = occurrence_end(first_start, first_end, first_end, tz, all_day=True)

        # THEN
        self.assertEqual(end, local_midnight_as_utc(datetime.date(2026, 11, 2), tz))
        self.assertEqual(end - first_end, datetime.timedelta(hours=25))


class TestCaseShiftedSeriesBounds(TestCase):
    def test_series_moves_by_the_occurrence_day_shift_to_the_new_wall_clock(self):
        for zone in ('Europe/Amsterdam', 'America/Los_Angeles'):
            with self.subTest(zone=zone):
                # GIVEN
                tz = ZoneInfo(zone)
                series_start = datetime.datetime(2026, 10, 5, 9, 0, tzinfo=tz)
                occurrence_start = datetime.datetime(2026, 11, 2, 9, 0, tzinfo=tz)
                new_start = datetime.datetime(2026, 11, 3, 14, 30, tzinfo=tz)

                # WHEN
                start, end = shifted_series_bounds(series_start, occurrence_start, new_start,
                                                   new_start + datetime.timedelta(hours=2), tz)

                # THEN
                self.assertEqual(start.astimezone(tz).replace(tzinfo=None), datetime.datetime(2026, 10, 6, 14, 30))
                self.assertEqual(end - start, datetime.timedelta(hours=2))

    def test_series_moves_a_day_when_its_occurrence_moves_past_local_midnight(self):
        # GIVEN
        tz = ZoneInfo('Asia/Tokyo')
        series_start = datetime.datetime(2026, 9, 7, 14, 30, tzinfo=datetime.timezone.utc)
        occurrence_start = datetime.datetime(2026, 9, 14, 14, 30, tzinfo=datetime.timezone.utc)
        new_start = datetime.datetime(2026, 9, 14, 15, 30, tzinfo=datetime.timezone.utc)

        # WHEN
        start, end = shifted_series_bounds(series_start, occurrence_start, new_start,
                                           new_start + datetime.timedelta(hours=1), tz)

        # THEN
        self.assertEqual(start.astimezone(tz).replace(tzinfo=None), datetime.datetime(2026, 9, 8, 0, 30),
                         'the move crosses midnight in Tokyo, though both times are Sep 14 in UTC')
        self.assertEqual(end - start, datetime.timedelta(hours=1))

    def test_all_day_series_moves_to_local_midnight_with_the_new_span(self):
        # GIVEN
        tz = ZoneInfo('Europe/Amsterdam')
        series_start = local_midnight_as_utc(datetime.date(2026, 10, 5), tz)
        occurrence_start = local_midnight_as_utc(datetime.date(2026, 10, 19), tz)
        new_start = local_midnight_as_utc(datetime.date(2026, 10, 21), tz)

        # WHEN
        start, end = shifted_series_bounds(series_start, occurrence_start, new_start,
                                           local_midnight_as_utc(datetime.date(2026, 10, 23), tz), tz, all_day=True)

        # THEN
        self.assertEqual(start, local_midnight_as_utc(datetime.date(2026, 10, 7), tz))
        self.assertEqual(end, local_midnight_as_utc(datetime.date(2026, 10, 9), tz))


class TestCaseShiftExceptionDates(TestCase):
    def test_exceptions_move_by_the_wall_clock_distance_across_dst(self):
        # GIVEN
        tz = ZoneInfo('Europe/Amsterdam')
        old_start = datetime.datetime(2026, 10, 19, 9, 0, tzinfo=tz)
        new_start = datetime.datetime(2026, 10, 20, 10, 0, tzinfo=tz)
        exception = datetime.datetime(2026, 11, 2, 9, 0, tzinfo=tz).astimezone(datetime.timezone.utc)

        # WHEN
        shifted = shift_exception_dates([exception.isoformat()], old_start, new_start, tz)

        # THEN
        self.assertEqual(shifted, ['2026-11-03T09:00:00Z'])

    def test_no_exceptions_returned_as_given(self):
        # GIVEN
        tz = ZoneInfo('Europe/Amsterdam')
        start = datetime.datetime(2026, 10, 19, 9, 0, tzinfo=tz)

        # WHEN
        shifted = shift_exception_dates(None, start, start + datetime.timedelta(days=1), tz)

        # THEN
        self.assertIsNone(shifted)


class TestCaseShiftDatetimeToDate(TestCase):
    def test_all_day_item_lands_on_midnight_east_of_the_source(self):
        # GIVEN
        midnight_in_chicago = local_midnight_as_utc(datetime.date(2026, 1, 8), ZoneInfo('America/Chicago'))

        # WHEN
        shifted = shift_datetime_to_date(midnight_in_chicago, datetime.date(2026, 1, 8), ZoneInfo('Asia/Tokyo'),
                                         all_day=True, source_tz=ZoneInfo('America/Chicago'))

        # THEN
        self.assertEqual(shifted, local_midnight_as_utc(datetime.date(2026, 1, 8), ZoneInfo('Asia/Tokyo')))

    def test_all_day_item_lands_on_midnight_west_of_the_source(self):
        # GIVEN
        midnight_in_tokyo = local_midnight_as_utc(datetime.date(2026, 1, 8), ZoneInfo('Asia/Tokyo'))

        # WHEN
        shifted = shift_datetime_to_date(midnight_in_tokyo, datetime.date(2026, 1, 8),
                                         ZoneInfo('America/Los_Angeles'), all_day=True,
                                         source_tz=ZoneInfo('Asia/Tokyo'))

        # THEN
        self.assertEqual(shifted, datetime.datetime(2026, 1, 8, 8, 0, tzinfo=datetime.timezone.utc))

    def test_timed_item_keeps_its_clock_time_on_each_side_of_dst(self):
        # GIVEN
        chicago = ZoneInfo('America/Chicago')
        winter = datetime.datetime(2026, 1, 7, 10, 0, tzinfo=chicago)
        summer = datetime.datetime(2026, 7, 7, 10, 0, tzinfo=chicago)

        # WHEN
        shifted_winter = shift_datetime_to_date(winter, winter.date(), ZoneInfo('Europe/Amsterdam'), source_tz=chicago)
        shifted_summer = shift_datetime_to_date(summer, summer.date(), ZoneInfo('Europe/Amsterdam'), source_tz=chicago)

        # THEN
        self.assertEqual(shifted_winter, datetime.datetime(2026, 1, 7, 9, 0, tzinfo=datetime.timezone.utc))
        self.assertEqual(shifted_summer, datetime.datetime(2026, 7, 7, 8, 0, tzinfo=datetime.timezone.utc))

    def test_timed_item_keeps_its_seconds(self):
        # GIVEN
        chicago = ZoneInfo('America/Chicago')
        end_of_day = datetime.datetime(2026, 1, 7, 23, 59, 59, tzinfo=chicago)

        # WHEN
        shifted = shift_datetime_to_date(end_of_day, end_of_day.date(), ZoneInfo('Asia/Tokyo'), source_tz=chicago)

        # THEN
        self.assertEqual(shifted, datetime.datetime(2026, 1, 7, 14, 59, 59, tzinfo=datetime.timezone.utc))

    def test_moves_onto_the_target_date_reading_the_clock_in_the_target_zone_without_a_source(self):
        # GIVEN
        tokyo = ZoneInfo('Asia/Tokyo')
        ten_am = datetime.datetime(2026, 1, 7, 10, 0, tzinfo=tokyo)

        # WHEN
        shifted = shift_datetime_to_date(ten_am, datetime.date(2026, 2, 2), tokyo)

        # THEN
        self.assertEqual(shifted, datetime.datetime(2026, 2, 2, 1, 0, tzinfo=datetime.timezone.utc))


class TestCaseReanchorRecurrenceRule(TestCase):
    def test_utc_until_keeps_its_wall_clock(self):
        # GIVEN
        rule = 'FREQ=WEEKLY;BYDAY=MO;UNTIL=20261219T055959Z'

        # WHEN
        reanchored = reanchor_recurrence_rule(rule, ZoneInfo('America/Chicago'), ZoneInfo('Asia/Tokyo'))

        # THEN
        self.assertEqual(reanchored, 'FREQ=WEEKLY;BYDAY=MO;UNTIL=20261218T145959Z')

    def test_date_only_until_returned_as_given(self):
        # GIVEN
        rule = 'FREQ=WEEKLY;BYDAY=MO;UNTIL=20261218'

        # WHEN
        reanchored = reanchor_recurrence_rule(rule, ZoneInfo('America/Chicago'), ZoneInfo('Asia/Tokyo'))

        # THEN
        self.assertEqual(reanchored, rule)

    def test_rule_without_until_returned_as_given(self):
        # GIVEN
        rule = 'RRULE:FREQ=DAILY;COUNT=5'

        # WHEN
        reanchored = reanchor_recurrence_rule(rule, ZoneInfo('America/Chicago'), ZoneInfo('Asia/Tokyo'))

        # THEN
        self.assertEqual(reanchored, rule)
