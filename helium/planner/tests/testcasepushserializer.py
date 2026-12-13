from django.test import TestCase

from helium.auth.tests.helpers import userhelper
from helium.common import enums
from helium.planner.serializers.pushserializer import PushReminderSerializer
from helium.planner.tests.helpers import (
    categoryhelper, coursegrouphelper, coursehelper, eventhelper, homeworkhelper, reminderhelper
)

REMINDER_KEYS = {'id', 'message', 'start_of_range', 'offset', 'offset_type', 'type', 'sent', 'dismissed',
                 'homework', 'event', 'course', 'user'}
HOMEWORK_KEYS = {'id', 'title', 'all_day', 'show_end_time', 'start', 'end', 'priority', 'current_grade',
                 'completed', 'completed_at', 'category', 'course', 'course_group', 'calendar_item_type'}
CATEGORY_KEYS = {'id', 'title', 'weight', 'average_grade', 'grade_by_weight', 'trend', 'color', 'course',
                 'course_group'}
COURSE_KEYS = {'id', 'title', 'room', 'credits', 'color', 'is_online', 'current_grade', 'trend', 'teacher_name',
               'teacher_email', 'start_date', 'end_date', 'exceptions', 'share_token', 'share_enabled',
               'course_group'}
EVENT_KEYS = {'id', 'title', 'all_day', 'show_end_time', 'start', 'end', 'priority', 'owner_id', 'user',
              'recurrence_rule', 'calendar_item_type'}


class TestCasePushSerializer(TestCase):
    def setUp(self):
        self.user = userhelper.given_a_user_exists()
        course_group = coursegrouphelper.given_course_group_exists(self.user)
        self.course = coursehelper.given_course_exists(course_group)
        self.category = categoryhelper.given_category_exists(self.course)

    def test_homework_reminder_payload_keys(self):
        # GIVEN
        homework = homeworkhelper.given_homework_exists(self.course, category=self.category)
        reminder = reminderhelper.given_reminder_exists(self.user, type=enums.PUSH, homework=homework)

        # WHEN
        payload = PushReminderSerializer(reminder).data

        # THEN
        self.assertEqual(set(payload), REMINDER_KEYS)
        self.assertEqual(set(payload['homework']), HOMEWORK_KEYS)
        self.assertEqual(set(payload['homework']['category']), CATEGORY_KEYS)
        self.assertEqual(set(payload['homework']['course']), COURSE_KEYS)

    def test_course_reminder_payload_keys(self):
        # GIVEN
        reminder = reminderhelper.given_reminder_exists(self.user, type=enums.PUSH, course=self.course)

        # WHEN
        payload = PushReminderSerializer(reminder).data

        # THEN
        self.assertEqual(set(payload), REMINDER_KEYS)
        self.assertEqual(set(payload['course']), COURSE_KEYS)

    def test_event_reminder_payload_keys(self):
        # GIVEN
        event = eventhelper.given_event_exists(self.user)
        reminder = reminderhelper.given_reminder_exists(self.user, type=enums.PUSH, event=event)

        # WHEN
        payload = PushReminderSerializer(reminder).data

        # THEN
        self.assertEqual(set(payload), REMINDER_KEYS)
        self.assertEqual(set(payload['event']), EVENT_KEYS)

    def test_course_payload_blanks_share_token_and_sends_share_enabled(self):
        # GIVEN
        self.course.share_enabled = True
        self.course.save()
        reminder = reminderhelper.given_reminder_exists(self.user, type=enums.PUSH, course=self.course)

        # WHEN
        payload = PushReminderSerializer(reminder).data

        # THEN
        self.assertNotEqual(self.course.share_token, '')
        self.assertEqual(payload['course']['share_token'], '')
        self.assertTrue(payload['course']['share_enabled'])
