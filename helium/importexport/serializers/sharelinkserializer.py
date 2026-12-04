import logging

from rest_framework import serializers

logger = logging.getLogger(__name__)


class SharedScheduleSerializer(serializers.Serializer):
    scope = serializers.ChoiceField(
        choices=('course_group', 'course'),
        help_text='`course_group` when the link shares a course group with its courses, `course` when it shares one '
                  'course.')

    schedule = serializers.JSONField(
        help_text='What importing the link adds, shaped like the `Export` schema, without sensitive data (grades, '
                  'completion, priorities, notes, reminders, attachments), and ids numbered from 1 in each section.')
