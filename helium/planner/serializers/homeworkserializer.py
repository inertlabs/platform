import logging
from zoneinfo import ZoneInfo

from django import forms
from django.db import models as django_models
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from helium.common import enums, errorcodes
from helium.common.serializers.fields import ExceptionDatesField, TzAwareDateTimeField
from helium.common.serializers.validation import validate_start_before_end
from helium.common.utils import gradeutils
from helium.common.utils.openapiutils import help_text_with_support_article
from helium.common.utils.validators import validate_recurrence_rule
from helium.planner.models import Homework, Category, Resource, Course
from helium.planner.serializers.attachmentserializer import AttachmentSerializer
from helium.planner.serializers.reminderserializer import ReminderSerializer
from helium.planner.services import recurrenceservice
from helium.planner.tasks import recalculate_category_grade
from helium.planner.utils import homeworkutils

logger = logging.getLogger(__name__)


class HomeworkSerializer(serializers.ModelSerializer):
    serializer_field_mapping = {
        **serializers.ModelSerializer.serializer_field_mapping,
        django_models.DateTimeField: TzAwareDateTimeField,
    }

    resources = serializers.PrimaryKeyRelatedField(many=True, required=False,
                                                   queryset=Resource.objects.all(),
                                                   help_text='A list of resources with which to associate.')

    notes = serializers.PrimaryKeyRelatedField(source='notes_set', many=True, read_only=True)

    course_group = serializers.IntegerField(source='course.course_group_id', read_only=True)

    exception_dates = ExceptionDatesField(required=False, allow_null=True,
                                          help_text=Homework._meta.get_field('exception_dates').help_text)

    calendar_item_type = serializers.ChoiceField(choices=enums.CALENDAR_ITEM_TYPE_CHOICES, read_only=True,
                                                 help_text='Which kind of calendar item this is; a client can key '
                                                           'rendering off it without inspecting the URL it came from.')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.context.get('request', None):
            self.fields['category'].queryset = Category.objects.for_user(self.context['request'].user.pk)
            self.fields['course'].queryset = Course.objects.for_user(self.context['request'].user.pk)
            # ManyToMany fields need to have their `child_relation` queryset modified instead
            self.fields['resources'].child_relation.queryset = Resource.objects.for_user(
                self.context['request'].user.pk)

    class Meta:
        model = Homework
        fields = (
            'id', 'title', 'all_day', 'show_end_time', 'start', 'end', 'priority',
            'current_grade', 'completed', 'completed_at', 'category', 'resources', 'attachments',
            'reminders', 'notes', 'course', 'course_group', 'recurrence_rule', 'exception_dates', 'created_at',
            'updated_at',
            # Property fields (which should also be declared as read-only)
            'calendar_item_type',)
        read_only_fields = ('attachments', 'reminders', 'notes', 'calendar_item_type', 'completed_at', 'created_at',
                            'updated_at',)
        extra_kwargs = {
            'recurrence_rule': {
                'validators': [validate_recurrence_rule],
                'help_text': 'iCalendar RRULE string (e.g. `FREQ=WEEKLY;BYDAY=MO,WE,FR`) that repeats it from '
                             '`start`, or null. Without `COUNT` or `UNTIL`, it repeats through the course\'s '
                             '`end_date`. A repeating Homework isn\'t completed or graded itself; complete each '
                             'occurrence with `scope=this`. With `completed=true` or a `current_grade` on a Homework '
                             'that doesn\'t repeat, that Homework stays one-time as the first occurrence (and is the '
                             'response), and a new repeating Homework with its reminders and resources starts at the '
                             'next date, incomplete and ungraded. With no next date, nothing more is created.',
            },
            'current_grade': {
                'help_text': help_text_with_support_article(
                    Homework, 'current_grade', 'grades-and-progress/how-helium-calculates-your-grades'),
            },
            'completed': {
                'help_text': help_text_with_support_article(
                    Homework, 'completed', 'grades-and-progress/setting-up-weighted-grading-assignment-categories'),
            },
        }

    def validate_current_grade(self, value):
        return gradeutils.normalize_ungraded(value)

    def validate(self, attrs):
        validate_start_before_end(attrs, self.instance)
        self._validate_category_in_course(attrs)

        repeated = getattr(self.instance, 'recurrence_rule', None)
        if repeated and attrs.get('recurrence_rule', repeated) and self._is_complete_or_graded(attrs):
            raise serializers.ValidationError(
                gettext("A repeating assignment can't be complete or graded. Complete or grade one of its "
                        'occurrences instead.'), code=errorcodes.REPEATING_HOMEWORK_NOT_COMPLETABLE)

        return attrs

    def create(self, validated_data):
        course = validated_data.get('course') or Course.objects.get(pk=validated_data['course_id'])
        recurrenceservice.prepare_write(validated_data, course.get_user())
        if validated_data.get('recurrence_rule'):
            validated_data['recurrence_rule'] = recurrenceservice.bound_to_course(
                validated_data['recurrence_rule'], validated_data['start'], validated_data['end'],
                validated_data.get('all_day', False), course)

        rule_after = self._pop_rule_to_repeat_after(validated_data)
        with transaction.atomic():
            instance = super().create(validated_data)
            if rule_after:
                recurrenceservice.repeat_after(instance, rule_after)

        return instance

    def _is_complete_or_graded(self, attrs):
        completed = attrs.get('completed', getattr(self.instance, 'completed', False))
        grade = attrs.get('current_grade', getattr(self.instance, 'current_grade', enums.UNGRADED))
        return completed or not grade.startswith(enums.UNGRADED_PREFIX)

    def _pop_rule_to_repeat_after(self, validated_data):
        if not validated_data.get('recurrence_rule') or not self._is_complete_or_graded(validated_data):
            return None
        return validated_data.pop('recurrence_rule')

    def _validate_category_in_course(self, attrs):
        if 'course' not in attrs and 'category' not in attrs:
            return

        category = attrs['category'] if 'category' in attrs else getattr(self.instance, 'category', None)
        if category is None:
            return

        if self.instance:
            course_id = attrs['course'].pk if 'course' in attrs else self.instance.course_id
        else:
            request = self.context.get('request')
            url_kwargs = (request.parser_context or {}).get('kwargs', {}) if request else {}
            course_id = url_kwargs.get('course') or (attrs['course'].pk if attrs.get('course') else None)

        if course_id is not None and category.course_id != int(course_id):
            raise serializers.ValidationError({'category': gettext("This category isn't in the assignment's class.")},
                                              code=errorcodes.CATEGORY_NOT_IN_CLASS)

    def update(self, instance, validated_data):
        recurrenceservice.prepare_write(validated_data, instance.get_user(), instance)
        if validated_data.get('recurrence_rule'):
            validated_data['recurrence_rule'] = recurrenceservice.bound_to_course(
                validated_data['recurrence_rule'], validated_data.get('start', instance.start),
                validated_data.get('end', instance.end), validated_data.get('all_day', instance.all_day),
                validated_data.get('course', instance.course))

        old_category = self.instance.category if 'category' in validated_data and self.instance.category != \
            validated_data['category'] else None

        rule_after = None if instance.recurrence_rule else self._pop_rule_to_repeat_after(validated_data)
        with transaction.atomic():
            instance = super().update(instance, validated_data)
            if rule_after:
                recurrenceservice.repeat_after(instance, rule_after)

        if old_category:
            moved_course = old_category.course_id != instance.course_id
            recalculate_category_grade(old_category.pk, recalculate_course=moved_course)

        return instance


class HomeworkExtendedSerializer(HomeworkSerializer):
    attachments = AttachmentSerializer(many=True)
    reminders = ReminderSerializer(many=True)

    overdue_occurrences = serializers.SerializerMethodField(
        help_text='With the `overdue=true` filter, the starts of the occurrences that are overdue (a one-time '
                  'homework\'s own `start`); otherwise null.')

    class Meta(HomeworkSerializer.Meta):
        fields = HomeworkSerializer.Meta.fields + ('overdue_occurrences',)
        read_only_fields = HomeworkSerializer.Meta.read_only_fields + ('overdue_occurrences',)

    @extend_schema_field(serializers.ListField(child=serializers.DateTimeField(), allow_null=True))
    def get_overdue_occurrences(self, obj):
        request = self.context.get('request')
        if request is None or not forms.NullBooleanField().to_python(request.query_params.get('overdue')):
            return None
        homework = {field: getattr(obj, field) for field in homeworkutils.OVERDUE_FIELDS}
        overdue, _ = homeworkutils.split_occurrences_by_overdue(homework, ZoneInfo(request.user.settings.time_zone),
                                                                timezone.now())
        return [serializers.DateTimeField().to_representation(start) for start in overdue]
