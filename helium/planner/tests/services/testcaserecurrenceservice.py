import datetime
import itertools
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import TestCase
from rest_framework.exceptions import NotFound, ValidationError

from helium.auth.tests.helpers import userhelper
from helium.common import errorcodes
from helium.common.utils import datetimeutils
from helium.planner.models import Event
from helium.planner.services import recurrenceservice, reminderservice
from helium.planner.tests.helpers import coursegrouphelper, coursehelper, eventhelper, reminderhelper


class TestCaseRecurrenceService(TestCase):
    def test_bound_to_course_keeps_a_rule_that_already_ends(self):
        # GIVEN
        user = userhelper.given_a_user_exists(time_zone='Europe/Amsterdam')
        course = coursehelper.given_course_exists(coursegrouphelper.given_course_group_exists(user))
        start = datetime.datetime(2017, 4, 3, 16, 0, tzinfo=datetime.timezone.utc)

        for rule in ('FREQ=WEEKLY;BYDAY=MO;COUNT=10', 'FREQ=WEEKLY;BYDAY=MO;UNTIL=20170710T235959Z'):
            with self.subTest(rule=rule):
                # WHEN
                bounded = recurrenceservice.bound_to_course(rule, start, start + datetime.timedelta(hours=1), False,
                                                            course)

                # THEN
                self.assertEqual(bounded, rule)

    def test_bound_to_course_ends_on_the_class_last_local_day(self):
        cases = (('America/Los_Angeles', datetime.time(23, 30)), ('Asia/Tokyo', datetime.time(0, 30)))
        for index, (zone, local_time) in enumerate(cases):
            with self.subTest(zone=zone):
                # GIVEN
                tz = ZoneInfo(zone)
                user = userhelper.given_a_user_exists(username=f'user{index}', email=f'user{index}@test.com',
                                                      time_zone=zone)
                course = coursehelper.given_course_exists(coursegrouphelper.given_course_group_exists(user),
                                                          end_date=datetime.date(2026, 3, 13))
                start = datetime.datetime.combine(datetime.date(2026, 3, 9), local_time, tzinfo=tz)

                # WHEN
                bounded = recurrenceservice.bound_to_course('FREQ=DAILY', start, start + datetime.timedelta(hours=1),
                                                            False, course)

                # THEN
                self.assertEqual([s.astimezone(tz).date().day for s, _ in datetimeutils.expand_recurrence(
                    bounded, start, start + datetime.timedelta(hours=1), tz)], [9, 10, 11, 12, 13],
                    'the last occurrence is the one on Mar 13, the class\'s last day, in the user\'s zone')


class TestCaseRecurrenceServiceOccurrenceReminders(TestCase):
    @mock.patch('helium.common.tasks.send_notifications')
    @mock.patch('django.utils.timezone.now')
    def test_detaching_an_occurrence_whose_reminder_just_fired_moves_it_without_sending_it_again(
            self, mock_now, mock_send_notifications):
        for index, (zone, given_series) in enumerate(_zones_and_series()):
            with self.subTest(zone=zone, series=given_series.__name__):
                # GIVEN
                mock_send_notifications.reset_mock()
                tz = ZoneInfo(zone)
                occurrence = datetime.datetime(2030, 5, 6, 9, 0, tzinfo=tz)
                mock_now.return_value = occurrence - datetime.timedelta(hours=1)
                user = _given_user_with_push_token(index, zone)
                series = given_series(user)
                fired = reminderhelper.given_reminder_exists(user, offset=15, **{_parent_field(series): series})
                mock_now.return_value = occurrence - datetime.timedelta(minutes=14)
                reminderservice.process_push_reminders()
                mock_now.return_value = occurrence - datetime.timedelta(minutes=10)

                # WHEN
                detached = recurrenceservice.detach_occurrence(type(series).objects.get(pk=series.pk), occurrence)
                mock_now.return_value = occurrence - datetime.timedelta(minutes=9)
                reminderservice.process_push_reminders()

                # THEN
                self.assertEqual(mock_send_notifications.call_count, 1)
                moved = detached.reminders.get()
                self.assertEqual(moved.pk, fired.pk,
                                 'the reminder that fired opens the occurrence it reminded of, now its own item')
                self.assertTrue(moved.sent)
                self.assertFalse(moved.dismissed, 'it stays in the notifications it was sent to')

    @mock.patch('django.utils.timezone.now')
    def test_moving_a_detached_occurrence_forward_rearms_its_already_fired_reminder(self, mock_now):
        for index, (zone, given_series) in enumerate(_zones_and_series()):
            with self.subTest(zone=zone, series=given_series.__name__):
                # GIVEN
                tz = ZoneInfo(zone)
                occurrence = datetime.datetime(2030, 5, 6, 9, 0, tzinfo=tz)
                mock_now.return_value = occurrence - datetime.timedelta(hours=1)
                user = userhelper.given_a_user_exists(username=f'user{index}', email=f'user{index}@test.com',
                                                      time_zone=zone)
                series = given_series(user)
                reminderhelper.given_reminder_exists(user, offset=15, **{_parent_field(series): series})
                mock_now.return_value = occurrence - datetime.timedelta(minutes=10)
                detached = recurrenceservice.detach_occurrence(series, occurrence)
                moved = occurrence + datetime.timedelta(days=2)

                # WHEN
                detached.start, detached.end = moved, moved + datetime.timedelta(hours=1)
                detached.save()

                # THEN
                reminder = detached.reminders.get()
                self.assertFalse(reminder.sent)
                self.assertFalse(reminder.dismissed)
                self.assertEqual(reminder.start_of_range, moved - datetime.timedelta(minutes=15))

    @mock.patch('helium.planner.handlers.signals.adjust_reminder_times')
    @mock.patch('helium.common.tasks.send_notifications')
    @mock.patch('django.utils.timezone.now')
    def test_detaching_the_armed_occurrence_moves_the_series_reminder_on_without_the_adjust_task(
            self, mock_now, mock_send_notifications, mock_adjust_reminder_times):
        for index, (zone, given_series) in enumerate(_zones_and_series()):
            with self.subTest(zone=zone, series=given_series.__name__):
                # GIVEN
                mock_send_notifications.reset_mock()
                tz = ZoneInfo(zone)
                occurrence = datetime.datetime(2030, 5, 6, 9, 0, tzinfo=tz)
                mock_now.return_value = occurrence - datetime.timedelta(days=1)
                user = _given_user_with_push_token(index, zone)
                series = given_series(user)
                armed = reminderhelper.given_reminder_exists(user, offset=15, **{_parent_field(series): series})

                # WHEN
                recurrenceservice.detach_occurrence(series, occurrence)
                mock_now.return_value = occurrence - datetime.timedelta(minutes=14)
                reminderservice.process_push_reminders()

                # THEN
                armed.refresh_from_db()
                self.assertFalse(armed.sent)
                self.assertEqual(armed.start_of_range,
                                 datetime.datetime(2030, 5, 13, 9, 0, tzinfo=tz) - datetime.timedelta(minutes=15))
                self.assertEqual(mock_send_notifications.call_count, 1)

    @mock.patch('helium.planner.handlers.signals.adjust_reminder_times')
    @mock.patch('helium.common.tasks.send_notifications')
    @mock.patch('django.utils.timezone.now')
    def test_deleting_the_armed_occurrence_moves_the_series_reminder_on_without_the_adjust_task(
            self, mock_now, mock_send_notifications, mock_adjust_reminder_times):
        for index, (zone, given_series) in enumerate(_zones_and_series()):
            with self.subTest(zone=zone, series=given_series.__name__):
                # GIVEN
                mock_send_notifications.reset_mock()
                tz = ZoneInfo(zone)
                occurrence = datetime.datetime(2030, 5, 6, 9, 0, tzinfo=tz)
                mock_now.return_value = occurrence - datetime.timedelta(days=1)
                user = _given_user_with_push_token(index, zone)
                series = given_series(user)
                armed = reminderhelper.given_reminder_exists(user, offset=15, **{_parent_field(series): series})

                # WHEN
                recurrenceservice.exclude_occurrence(series, occurrence)
                mock_now.return_value = occurrence - datetime.timedelta(minutes=14)
                reminderservice.process_push_reminders()

                # THEN
                armed.refresh_from_db()
                self.assertFalse(armed.sent)
                self.assertEqual(armed.start_of_range,
                                 datetime.datetime(2030, 5, 13, 9, 0, tzinfo=tz) - datetime.timedelta(minutes=15))
                mock_send_notifications.assert_not_called()


class TestCaseRecurrenceServiceConcurrentWrites(TestCase):
    def test_detaching_from_a_stale_series_keeps_the_occurrence_detached_meanwhile(self):
        for index, (zone, given_series) in enumerate(_zones_and_series()):
            with self.subTest(zone=zone, series=given_series.__name__):
                # GIVEN
                series = given_series(_given_user(index, zone))
                stale = type(series).objects.get(pk=series.pk)
                first, second = _first_two_occurrences(series)
                recurrenceservice.detach_occurrence(type(series).objects.get(pk=series.pk), first)

                # WHEN
                recurrenceservice.detach_occurrence(stale, second)

                # THEN
                series.refresh_from_db()
                self.assertEqual(series.exception_dates,
                                 [datetimeutils.as_utc_iso(first), datetimeutils.as_utc_iso(second)])

    def test_detaching_an_occurrence_detached_meanwhile_is_rejected(self):
        for index, (zone, given_series) in enumerate(_zones_and_series()):
            with self.subTest(zone=zone, series=given_series.__name__):
                # GIVEN
                series = given_series(_given_user(index, zone))
                stale = type(series).objects.get(pk=series.pk)
                first, _ = _first_two_occurrences(series)
                recurrenceservice.detach_occurrence(type(series).objects.get(pk=series.pk), first)

                # WHEN
                with self.assertRaises(ValidationError) as context:
                    recurrenceservice.detach_occurrence(stale, first)

                # THEN
                self.assertEqual(context.exception.get_codes(), {'occurrence_start': errorcodes.OCCURRENCE_NOT_FOUND})
                self.assertEqual(type(series).objects.filter(start=first, recurrence_rule__isnull=True).count(), 1)

    def test_deleting_from_a_stale_series_keeps_the_occurrence_deleted_meanwhile(self):
        for index, (zone, given_series) in enumerate(_zones_and_series()):
            with self.subTest(zone=zone, series=given_series.__name__):
                # GIVEN
                series = given_series(_given_user(index, zone))
                stale = type(series).objects.get(pk=series.pk)
                first, second = _first_two_occurrences(series)
                recurrenceservice.exclude_occurrence(type(series).objects.get(pk=series.pk), first)

                # WHEN
                recurrenceservice.exclude_occurrence(stale, second)

                # THEN
                series.refresh_from_db()
                self.assertEqual(series.exception_dates,
                                 [datetimeutils.as_utc_iso(first), datetimeutils.as_utc_iso(second)])

    def test_detaching_from_a_series_deleted_meanwhile_is_not_found(self):
        for index, (zone, given_series) in enumerate(_zones_and_series()):
            with self.subTest(zone=zone, series=given_series.__name__):
                # GIVEN
                series = given_series(_given_user(index, zone))
                first, _ = _first_two_occurrences(series)
                type(series).objects.get(pk=series.pk).delete()

                # WHEN
                with self.assertRaises(NotFound):
                    recurrenceservice.detach_occurrence(series, first)

                # THEN
                self.assertFalse(type(series).objects.filter(start=first).exists())


def _zones_and_series():
    return [(zone, given_series) for zone in ('Europe/Amsterdam', 'America/Los_Angeles')
            for given_series in (_given_weekly_event, _given_weekly_homework)]


def _given_weekly_event(user):
    return eventhelper.given_weekly_event_exists(user)


def _given_weekly_homework(user):
    return coursehelper.given_weekly_homework_in_a_new_course_exists(user)


def _given_user_with_push_token(index, zone):
    user = _given_user(index, zone)
    userhelper.given_user_push_token_exists(user)
    return user


def _parent_field(series):
    return 'event' if isinstance(series, Event) else 'homework'


def _given_user(index, zone):
    return userhelper.given_a_user_exists(username=f'user{index}', email=f'user{index}@test.com', time_zone=zone)


def _first_two_occurrences(series):
    return [start for start, _ in itertools.islice(series.occurrences(), 2)]
