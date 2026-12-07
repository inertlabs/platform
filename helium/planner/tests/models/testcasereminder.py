import datetime
from unittest import mock
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import IntegrityError
from django.test import TestCase
from django.utils import timezone

from helium.auth.tests.helpers import userhelper
from helium.common import enums
from helium.common.utils import datetimeutils
from helium.planner.models import Reminder
from helium.planner.tests.helpers import (
    coursegrouphelper, coursehelper, courseschedulehelper, homeworkhelper, eventhelper, reminderhelper
)


class TestCaseReminder(TestCase):
    def test_parent_change_triggers_reminder_update(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        event = eventhelper.given_event_exists(user)
        course_group = coursegrouphelper.given_course_group_exists(user)
        course = coursehelper.given_course_exists(course_group)
        homework = homeworkhelper.given_homework_exists(course)
        reminder1 = reminderhelper.given_reminder_exists(user, event=event)
        reminder2 = reminderhelper.given_reminder_exists(user, homework=homework)

        # WHEN
        event.start = datetime.datetime(2019, 5, 8, 12, 0, 0, tzinfo=datetime.timezone.utc)
        event.save()
        homework.start = datetime.datetime(2019, 1, 8, 10, 0, 0, tzinfo=datetime.timezone.utc)
        homework.save()

        # THEN
        reminder1.refresh_from_db()
        reminder2.refresh_from_db()
        self.assertEqual(reminder1.start_of_range,
                         datetime.datetime(2019, 5, 8, 11, 45, 0, tzinfo=datetime.timezone.utc))
        self.assertEqual(reminder2.start_of_range,
                         datetime.datetime(2019, 1, 8, 9, 45, 0, tzinfo=datetime.timezone.utc))

    def test_send_window_excludes_stale_reminders(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        event = eventhelper.given_event_exists(user)
        reminder = reminderhelper.given_reminder_exists(user, event=event)
        beyond_window = timezone.now() - datetime.timedelta(minutes=settings.REMINDER_SEND_WINDOW_MINUTES + 1)
        Reminder.objects.filter(pk=reminder.pk).update(start_of_range=beyond_window)

        # THEN
        self.assertNotIn(reminder, Reminder.objects.for_today())

        # WHEN
        within_window = timezone.now() - datetime.timedelta(minutes=settings.REMINDER_SEND_WINDOW_MINUTES - 1)
        Reminder.objects.filter(pk=reminder.pk).update(start_of_range=within_window)

        # THEN
        self.assertIn(reminder, Reminder.objects.for_today())

    @mock.patch('django.utils.timezone.now')
    def test_send_window_includes_a_reminder_exactly_at_either_end(self, mock_now):
        # GIVEN
        mock_now.return_value = datetime.datetime(2026, 3, 10, 9, 0, tzinfo=datetime.timezone.utc)
        user = userhelper.given_a_user_exists()
        reminder = reminderhelper.given_reminder_exists(user, event=eventhelper.given_event_exists(user))

        for start_of_range in (mock_now.return_value,
                               mock_now.return_value - datetime.timedelta(
                                   minutes=settings.REMINDER_SEND_WINDOW_MINUTES)):
            with self.subTest(start_of_range=start_of_range):
                # WHEN
                Reminder.objects.filter(pk=reminder.pk).update(start_of_range=start_of_range)

                # THEN
                self.assertIn(reminder, Reminder.objects.for_today())

    def test_event_date_change_recalculates_start_of_range_within_send_window(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        event = eventhelper.given_event_exists(user)
        reminder = reminderhelper.given_reminder_exists(user, event=event, sent=True)

        # WHEN
        new_start = datetime.datetime(2030, 5, 8, 12, 0, 0, tzinfo=datetime.timezone.utc)
        event.start = new_start
        event.end = new_start + datetime.timedelta(hours=1)
        event.save()

        # THEN
        reminder.refresh_from_db()
        self.assertEqual(reminder.start_of_range,
                         datetime.datetime(2030, 5, 8, 11, 45, 0, tzinfo=datetime.timezone.utc))
        self.assertFalse(reminder.sent)

    def test_event_date_change_recalculates_start_of_range_outside_send_window(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        event = eventhelper.given_event_exists(user)
        reminder = reminderhelper.given_reminder_exists(user, event=event, sent=True)

        # WHEN
        new_start = datetime.datetime(2016, 5, 8, 12, 0, 0, tzinfo=datetime.timezone.utc)
        event.start = new_start
        event.end = new_start + datetime.timedelta(hours=2)
        event.save()

        # THEN
        reminder.refresh_from_db()
        self.assertEqual(reminder.start_of_range,
                         datetime.datetime(2016, 5, 8, 11, 45, 0, tzinfo=datetime.timezone.utc))
        self.assertTrue(reminder.sent)

    def test_event_time_change_recalculates_start_of_range_within_send_window(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        event = eventhelper.given_event_exists(
            user,
            start=datetime.datetime(2030, 5, 8, 12, 0, 0, tzinfo=datetime.timezone.utc),
            end=datetime.datetime(2030, 5, 8, 14, 0, 0, tzinfo=datetime.timezone.utc))
        reminder = reminderhelper.given_reminder_exists(user, event=event, sent=True)

        # WHEN
        new_start = datetime.datetime(2030, 5, 8, 14, 0, 0, tzinfo=datetime.timezone.utc)
        event.start = new_start
        event.end = new_start + datetime.timedelta(hours=2)
        event.save()

        # THEN
        reminder.refresh_from_db()
        self.assertEqual(reminder.start_of_range,
                         datetime.datetime(2030, 5, 8, 13, 45, 0, tzinfo=datetime.timezone.utc))
        self.assertFalse(reminder.sent)

    def test_event_time_change_recalculates_start_of_range_outside_send_window(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        event = eventhelper.given_event_exists(user)
        reminder = reminderhelper.given_reminder_exists(user, event=event, sent=True)

        # WHEN
        new_start = datetime.datetime(2017, 5, 8, 10, 0, 0, tzinfo=datetime.timezone.utc)
        event.start = new_start
        event.end = new_start + datetime.timedelta(hours=2)
        event.save()

        # THEN
        reminder.refresh_from_db()
        self.assertEqual(reminder.start_of_range,
                         datetime.datetime(2017, 5, 8, 9, 45, 0, tzinfo=datetime.timezone.utc))
        self.assertTrue(reminder.sent)

    def test_homework_date_change_recalculates_start_of_range_within_send_window(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        course_group = coursegrouphelper.given_course_group_exists(user)
        course = coursehelper.given_course_exists(course_group)
        homework = homeworkhelper.given_homework_exists(course)
        reminder = reminderhelper.given_reminder_exists(user, homework=homework, sent=True)

        # WHEN
        new_start = datetime.datetime(2030, 5, 8, 16, 0, 0, tzinfo=datetime.timezone.utc)
        homework.start = new_start
        homework.end = new_start + datetime.timedelta(hours=2)
        homework.save()

        # THEN
        reminder.refresh_from_db()
        self.assertEqual(reminder.start_of_range,
                         datetime.datetime(2030, 5, 8, 15, 45, 0, tzinfo=datetime.timezone.utc))
        self.assertFalse(reminder.sent)

    def test_homework_date_change_recalculates_start_of_range_outside_send_window(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        course_group = coursegrouphelper.given_course_group_exists(user)
        course = coursehelper.given_course_exists(course_group)
        homework = homeworkhelper.given_homework_exists(course)
        reminder = reminderhelper.given_reminder_exists(user, homework=homework, sent=True)

        # WHEN
        new_start = datetime.datetime(2016, 5, 8, 16, 0, 0, tzinfo=datetime.timezone.utc)
        homework.start = new_start
        homework.end = new_start + datetime.timedelta(hours=2)
        homework.save()

        # THEN
        reminder.refresh_from_db()
        self.assertEqual(reminder.start_of_range,
                         datetime.datetime(2016, 5, 8, 15, 45, 0, tzinfo=datetime.timezone.utc))
        self.assertTrue(reminder.sent)

    def test_homework_time_change_recalculates_start_of_range_within_send_window(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        course_group = coursegrouphelper.given_course_group_exists(user)
        course = coursehelper.given_course_exists(course_group)
        homework = homeworkhelper.given_homework_exists(
            course,
            start=datetime.datetime(2030, 5, 8, 16, 0, 0, tzinfo=datetime.timezone.utc),
            end=datetime.datetime(2030, 5, 8, 18, 0, 0, tzinfo=datetime.timezone.utc))
        reminder = reminderhelper.given_reminder_exists(user, homework=homework, sent=True)

        # WHEN
        new_start = datetime.datetime(2030, 5, 8, 18, 0, 0, tzinfo=datetime.timezone.utc)
        homework.start = new_start
        homework.end = new_start + datetime.timedelta(hours=2)
        homework.save()

        # THEN
        reminder.refresh_from_db()
        self.assertEqual(reminder.start_of_range,
                         datetime.datetime(2030, 5, 8, 17, 45, 0, tzinfo=datetime.timezone.utc))
        self.assertFalse(reminder.sent)

    def test_homework_time_change_recalculates_start_of_range_outside_send_window(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        course_group = coursegrouphelper.given_course_group_exists(user)
        course = coursehelper.given_course_exists(course_group)
        homework = homeworkhelper.given_homework_exists(course)
        reminder = reminderhelper.given_reminder_exists(user, homework=homework, sent=True)

        # WHEN
        new_start = datetime.datetime(2017, 5, 8, 14, 0, 0, tzinfo=datetime.timezone.utc)
        homework.start = new_start
        homework.end = new_start + datetime.timedelta(hours=2)
        homework.save()

        # THEN
        reminder.refresh_from_db()
        self.assertEqual(reminder.start_of_range,
                         datetime.datetime(2017, 5, 8, 13, 45, 0, tzinfo=datetime.timezone.utc))
        self.assertTrue(reminder.sent)

    def test_event_date_change_within_send_window_rearms_dismissed_reminder(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        event = eventhelper.given_event_exists(user)
        reminder = reminderhelper.given_reminder_exists(user, event=event, sent=True, dismissed=True)

        # WHEN
        new_start = datetime.datetime(2030, 5, 8, 12, 0, 0, tzinfo=datetime.timezone.utc)
        event.start = new_start
        event.end = new_start + datetime.timedelta(hours=1)
        event.save()

        # THEN
        reminder.refresh_from_db()
        self.assertEqual(reminder.start_of_range,
                         datetime.datetime(2030, 5, 8, 11, 45, 0, tzinfo=datetime.timezone.utc))
        self.assertFalse(reminder.sent)
        self.assertFalse(reminder.dismissed)

    def test_homework_date_change_within_send_window_rearms_dismissed_reminder(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        course_group = coursegrouphelper.given_course_group_exists(user)
        course = coursehelper.given_course_exists(course_group)
        homework = homeworkhelper.given_homework_exists(course)
        reminder = reminderhelper.given_reminder_exists(user, homework=homework, sent=True, dismissed=True)

        # WHEN
        new_start = datetime.datetime(2030, 5, 8, 16, 0, 0, tzinfo=datetime.timezone.utc)
        homework.start = new_start
        homework.end = new_start + datetime.timedelta(hours=2)
        homework.save()

        # THEN
        reminder.refresh_from_db()
        self.assertEqual(reminder.start_of_range,
                         datetime.datetime(2030, 5, 8, 15, 45, 0, tzinfo=datetime.timezone.utc))
        self.assertFalse(reminder.sent)
        self.assertFalse(reminder.dismissed)

    def test_event_date_change_outside_send_window_leaves_dismissed_reminder_alone(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        event = eventhelper.given_event_exists(user)
        reminder = reminderhelper.given_reminder_exists(user, event=event, sent=True, dismissed=True)

        # WHEN
        new_start = datetime.datetime(2017, 5, 8, 12, 0, 0, tzinfo=datetime.timezone.utc)
        event.start = new_start
        event.end = new_start + datetime.timedelta(hours=1)
        event.save()

        # THEN
        reminder.refresh_from_db()
        self.assertEqual(reminder.start_of_range,
                         datetime.datetime(2017, 5, 8, 11, 45, 0, tzinfo=datetime.timezone.utc))
        self.assertTrue(reminder.sent)
        self.assertTrue(reminder.dismissed)

    def test_rearmed_dismissed_reminder_becomes_sendable_again(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        event = eventhelper.given_event_exists(user)
        reminder = reminderhelper.given_reminder_exists(user, event=event, sent=True, dismissed=True)

        # WHEN
        new_start = timezone.now() + datetime.timedelta(minutes=15)
        event.start = new_start
        event.end = new_start + datetime.timedelta(hours=1)
        event.save()

        # THEN
        reminder.refresh_from_db()
        self.assertIn(reminder, Reminder.objects.active())
        self.assertIn(reminder, Reminder.objects.unsent().for_today())

    def test_active_course_series_is_unique_at_the_database(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        course_group = coursegrouphelper.given_course_group_exists(user)
        course = coursehelper.given_course_exists(course_group)
        reminderhelper.given_reminder_exists(user, course=course, offset=30,
                                             start_of_range=timezone.now())

        # WHEN / THEN
        with self.assertRaises(IntegrityError):
            reminderhelper.given_reminder_exists(user, course=course, offset=30,
                                                 start_of_range=timezone.now())

    def test_sent_course_reminders_do_not_occupy_the_active_series_slot(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        course_group = coursegrouphelper.given_course_group_exists(user)
        course = coursehelper.given_course_exists(course_group)
        past = reminderhelper.given_reminder_exists(user, course=course, offset=30, sent=True,
                                                    start_of_range=timezone.now())
        dismissed = reminderhelper.given_reminder_exists(user, course=course, offset=30, sent=True,
                                                         dismissed=True,
                                                         start_of_range=timezone.now())

        # WHEN
        active = reminderhelper.given_reminder_exists(user, course=course, offset=30,
                                                      start_of_range=timezone.now())

        # THEN
        past.refresh_from_db()
        dismissed.refresh_from_db()
        active.refresh_from_db()
        self.assertIsNone(past.active_course_series)
        self.assertIsNone(dismissed.active_course_series)
        self.assertEqual(active.active_course_series, course.pk)


class TestCaseRecurringEventReminder(TestCase):
    @mock.patch('django.utils.timezone.now')
    def test_unsent_reminder_tracks_the_next_upcoming_occurrence(self, mock_now):
        mock_now.return_value = datetime.datetime(2030, 5, 6, 6, 0, tzinfo=datetime.timezone.utc)
        for zone, expected in (('Europe/Amsterdam',
                                datetime.datetime(2030, 5, 6, 6, 30, tzinfo=datetime.timezone.utc)),
                               ('America/Los_Angeles',
                                datetime.datetime(2030, 5, 6, 15, 30, tzinfo=datetime.timezone.utc))):
            with self.subTest(zone=zone):
                # GIVEN
                user = userhelper.given_a_user_exists(username=zone, email=f'{zone.replace("/", "")}@test.com',
                                                      time_zone=zone)
                event = eventhelper.given_weekly_event_exists(user)

                # WHEN
                reminder = reminderhelper.given_reminder_exists(user, event=event, offset=30)

                # THEN
                self.assertEqual(reminder.start_of_range, expected)
                self.assertFalse(reminder.sent)

    @mock.patch('django.utils.timezone.now')
    def test_unsent_reminder_skips_an_excluded_occurrence(self, mock_now):
        # GIVEN
        mock_now.return_value = datetime.datetime(2030, 5, 6, 6, 0, tzinfo=datetime.timezone.utc)
        user = userhelper.given_a_user_exists(time_zone='Europe/Amsterdam')
        event = eventhelper.given_weekly_event_exists(user, exception_dates=['2030-05-06T07:00:00Z'])

        # WHEN
        reminder = reminderhelper.given_reminder_exists(user, event=event, offset=30)

        # THEN
        self.assertEqual(reminder.start_of_range, datetime.datetime(2030, 5, 13, 6, 30, tzinfo=datetime.timezone.utc))

    @mock.patch('django.utils.timezone.now')
    def test_sent_reminder_keeps_the_occurrence_it_fired_for_when_the_series_moves(self, mock_now):
        # GIVEN
        mock_now.return_value = datetime.datetime(2030, 5, 6, 7, 30, tzinfo=datetime.timezone.utc)
        user = userhelper.given_a_user_exists(time_zone='Europe/Amsterdam')
        event = eventhelper.given_weekly_event_exists(user)
        fired_at = datetime.datetime(2030, 5, 6, 6, 30, tzinfo=datetime.timezone.utc)
        fired = reminderhelper.given_reminder_exists(user, event=event, offset=30, sent=True,
                                                     start_of_range=fired_at)

        # WHEN
        event.start += datetime.timedelta(hours=2)
        event.end += datetime.timedelta(hours=2)
        event.save()
        fired.save()

        # THEN
        fired.refresh_from_db()
        self.assertTrue(fired.sent)
        self.assertEqual(fired.start_of_range, fired_at)

    @mock.patch('django.utils.timezone.now')
    def test_unsent_reminder_on_an_ended_series_falls_back_to_the_series_start(self, mock_now):
        # GIVEN
        mock_now.return_value = datetime.datetime(2030, 5, 6, 6, 0, tzinfo=datetime.timezone.utc)
        user = userhelper.given_a_user_exists(time_zone='Europe/Amsterdam')
        start = datetime.datetime(2030, 4, 1, 9, 0, tzinfo=ZoneInfo('Europe/Amsterdam'))
        event = eventhelper.given_weekly_event_exists(user, start=start,
                                                      recurrence_rule='FREQ=WEEKLY;BYDAY=MO;COUNT=2')

        # WHEN
        reminder = reminderhelper.given_reminder_exists(user, event=event, offset=30)

        # THEN
        self.assertEqual(reminder.start_of_range, start - datetime.timedelta(minutes=30))
        self.assertFalse(reminder.sent)

    @mock.patch('django.utils.timezone.now')
    def test_editing_the_series_in_the_send_window_never_rearms_the_occurrence_that_fired(self, mock_now):
        # GIVEN
        mock_now.return_value = datetime.datetime(2030, 5, 6, 6, 40, tzinfo=datetime.timezone.utc)
        user = userhelper.given_a_user_exists(time_zone='Europe/Amsterdam')
        event = eventhelper.given_weekly_event_exists(user)
        reminderhelper.given_reminder_exists(
            user, event=event, offset=30, sent=True,
            start_of_range=datetime.datetime(2030, 5, 6, 6, 30, tzinfo=datetime.timezone.utc))
        successor = reminderhelper.given_reminder_exists(user, event=event, offset=30)

        # WHEN
        event.title = 'Renamed'
        event.save()
        successor.save()

        # THEN
        successor.refresh_from_db()
        self.assertEqual(successor.start_of_range, datetime.datetime(2030, 5, 13, 6, 30, tzinfo=datetime.timezone.utc))


class TestCaseReminderOffsetAcrossDst(TestCase):
    def test_days_and_weeks_offsets_keep_the_local_time_across_dst(self):
        for zone, starts_at, offset, offset_type, expected in (
                ('America/Los_Angeles', datetime.datetime(2026, 3, 8, 10, 0), 1, enums.DAYS,
                 datetime.datetime(2026, 3, 7, 10, 0)),
                ('Europe/Amsterdam', datetime.datetime(2026, 3, 29, 10, 0), 1, enums.DAYS,
                 datetime.datetime(2026, 3, 28, 10, 0)),
                ('America/Los_Angeles', datetime.datetime(2026, 11, 4, 10, 0), 1, enums.WEEKS,
                 datetime.datetime(2026, 10, 28, 10, 0)),
                ('Europe/Amsterdam', datetime.datetime(2026, 10, 28, 10, 0), 1, enums.WEEKS,
                 datetime.datetime(2026, 10, 21, 10, 0))):
            with self.subTest(zone=zone, starts_at=starts_at):
                # GIVEN
                user = userhelper.given_a_user_exists(username=f'{zone}{starts_at:%m%d}',
                                                      email=f'{zone.replace("/", "")}{starts_at:%m%d}@test.com',
                                                      time_zone=zone)
                start = starts_at.replace(tzinfo=ZoneInfo(zone)).astimezone(datetime.timezone.utc)
                event = eventhelper.given_event_exists(user, start=start, end=start + datetime.timedelta(hours=1))

                # WHEN
                reminder = reminderhelper.given_reminder_exists(user, event=event, offset=offset,
                                                                offset_type=offset_type)

                # THEN
                self.assertEqual(reminder.start_of_range, expected.replace(tzinfo=ZoneInfo(zone)),
                                 'a reminder days or weeks before fires at the same local time across a DST change')

    def test_minutes_and_hours_offsets_are_elapsed_time_across_dst(self):
        for offset, offset_type in ((24, enums.HOURS), (1440, enums.MINUTES)):
            with self.subTest(offset_type=offset_type):
                # GIVEN
                user = userhelper.given_a_user_exists(username=f'user{offset_type}',
                                                      email=f'user{offset_type}@test.com',
                                                      time_zone='America/Los_Angeles')
                start = datetime.datetime(2026, 3, 8, 17, 0, tzinfo=datetime.timezone.utc)
                event = eventhelper.given_event_exists(user, start=start, end=start + datetime.timedelta(hours=1))

                # WHEN
                reminder = reminderhelper.given_reminder_exists(user, event=event, offset=offset,
                                                                offset_type=offset_type)

                # THEN
                self.assertEqual(reminder.start_of_range, start - datetime.timedelta(hours=24),
                                 '24 hours before a 10 AM start on the day DST begins is 9 AM the day before')

    @mock.patch('django.utils.timezone.now')
    def test_reminder_on_a_repeating_all_day_event_refers_to_the_whole_short_day_dst_begins(self, mock_now):
        # GIVEN
        mock_now.return_value = datetime.datetime(2026, 3, 28, 22, 0, tzinfo=datetime.timezone.utc)
        tz = ZoneInfo('Europe/Amsterdam')
        user = userhelper.given_a_user_exists(time_zone='Europe/Amsterdam')
        event = eventhelper.given_event_exists(
            user, start=datetimeutils.local_midnight_as_utc(datetime.date(2026, 3, 27), tz),
            end=datetimeutils.local_midnight_as_utc(datetime.date(2026, 3, 28), tz), all_day=True,
            recurrence_rule='FREQ=DAILY')

        # WHEN
        reminder = reminderhelper.given_reminder_exists(user, event=event, offset=30)

        # THEN
        self.assertEqual(reminder.occurrence_bounds(),
                         (datetimeutils.local_midnight_as_utc(datetime.date(2026, 3, 29), tz),
                          datetimeutils.local_midnight_as_utc(datetime.date(2026, 3, 30), tz)),
                         'Mar 29 is 23 hours long in Amsterdam')

    @mock.patch('django.utils.timezone.now')
    def test_repeating_item_reminder_days_before_keeps_the_local_time_and_finds_its_occurrence(self, mock_now):
        # GIVEN
        mock_now.return_value = datetime.datetime(2026, 3, 6, 19, 0, tzinfo=datetime.timezone.utc)
        user = userhelper.given_a_user_exists(time_zone='America/Los_Angeles')
        start = datetime.datetime(2026, 3, 2, 18, 0, tzinfo=datetime.timezone.utc)
        event = eventhelper.given_weekly_event_exists(user, start=start, recurrence_rule='FREQ=DAILY')

        # WHEN
        reminder = reminderhelper.given_reminder_exists(user, event=event, offset=1, offset_type=enums.DAYS)

        # THEN
        self.assertEqual(reminder.start_of_range,
                         datetime.datetime(2026, 3, 7, 10, 0, tzinfo=ZoneInfo('America/Los_Angeles')),
                         'the Mar 7 occurrence\'s reminder has passed, so it is armed for Mar 8 at 10 AM')
        self.assertEqual(reminder.occurrence_bounds()[0],
                         datetime.datetime(2026, 3, 8, 10, 0, tzinfo=ZoneInfo('America/Los_Angeles')))

    @mock.patch('django.utils.timezone.now')
    def test_course_reminder_days_before_keeps_the_local_time_across_dst(self, mock_now):
        # GIVEN
        mock_now.return_value = datetime.datetime(2026, 3, 6, 19, 0, tzinfo=datetime.timezone.utc)
        user = userhelper.given_a_user_exists(time_zone='America/Los_Angeles')
        course_group = coursegrouphelper.given_course_group_exists(user, start_date=datetime.date(2026, 3, 1),
                                                                   end_date=datetime.date(2026, 3, 31))
        course = coursehelper.given_course_exists(course_group, start_date=datetime.date(2026, 3, 1),
                                                  end_date=datetime.date(2026, 3, 31))
        courseschedulehelper.given_course_schedule_exists(course, days_of_week='1000000',
                                                          sun_start_time=datetime.time(10, 0),
                                                          sun_end_time=datetime.time(11, 0))

        # WHEN
        reminder = reminderhelper.given_reminder_exists(user, course=course, offset=1, offset_type=enums.DAYS)

        # THEN
        self.assertEqual(reminder.start_of_range,
                         datetime.datetime(2026, 3, 7, 10, 0, tzinfo=ZoneInfo('America/Los_Angeles')),
                         'the reminder for Sunday\'s 10 AM class fires at 10 AM Saturday, before DST begins')
