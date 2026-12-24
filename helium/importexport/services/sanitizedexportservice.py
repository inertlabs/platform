import logging
from typing import Any, Dict, NamedTuple, Tuple, Union

from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from helium.common import enums, errorcodes
from helium.common.utils import gradeutils
from helium.planner.models import CourseGroup, Course, CourseSchedule, Category, Homework, Resource, ResourceGroup
from helium.planner.serializers.categoryserializer import CategorySerializer
from helium.planner.serializers.coursegroupserializer import CourseGroupSerializer
from helium.planner.serializers.coursescheduleserializer import CourseScheduleSerializer
from helium.planner.serializers.courseserializer import CourseSerializer
from helium.planner.serializers.homeworkserializer import HomeworkSerializer
from helium.planner.serializers.resourcegroupserializer import ResourceGroupSerializer
from helium.planner.serializers.resourceserializer import ResourceSerializer
from helium.planner.services import recurrenceservice
from helium.planner.utils import shareutils

logger = logging.getLogger(__name__)

_ROW_KEYS = ('id', 'created_at', 'updated_at')


class ShareRule(NamedTuple):
    """
    How each of a model's fields is shared: `share` fields are copied, `reset` fields are written with the value a new
    item starts with (a function is given the shared item's value), `replace` fields are re-pointed to the recipient's
    (or the copied) objects, and `never` fields don't leave the server. Every field of the model is in exactly one.
    """
    share: Tuple[str, ...]
    reset: Dict[str, Any]
    replace: Tuple[str, ...]
    never: Tuple[str, ...]


SHARE_RULES = {
    CourseGroup: ShareRule(
        share=('title', 'start_date', 'end_date', 'grade_scale', 'grade_scale_template', 'exceptions'),
        reset={'overall_grade': enums.NO_GRADE, 'trend': None, 'gpa': enums.NO_GRADE},
        replace=('user',),
        never=_ROW_KEYS + ('shown_on_calendar', 'example_schedule', 'share_token', 'share_enabled')),
    Course: ShareRule(
        share=('title', 'room', 'credits', 'color', 'website', 'is_online', 'grade_scale', 'grade_scale_template',
               'teacher_name', 'teacher_email', 'start_date', 'end_date', 'exceptions'),
        reset={'current_grade': enums.NO_GRADE, 'grade_point': enums.NO_GRADE, 'trend': None},
        replace=('course_group',),
        never=_ROW_KEYS + ('share_token', 'share_enabled')),
    CourseSchedule: ShareRule(
        share=('days_of_week', 'sun_start_time', 'sun_end_time', 'mon_start_time', 'mon_end_time', 'tue_start_time',
               'tue_end_time', 'wed_start_time', 'wed_end_time', 'thu_start_time', 'thu_end_time', 'fri_start_time',
               'fri_end_time', 'sat_start_time', 'sat_end_time', 'cycle_length', 'anchor_date', 'cycle_slots',
               'is_week_based', 'week_offset', 'start_date', 'end_date', 'template', 'exceptions'),
        reset={},
        replace=('course',),
        never=_ROW_KEYS),
    Category: ShareRule(
        share=('title', 'weight', 'color'),
        reset={'average_grade': enums.NO_GRADE, 'grade_by_weight': 0, 'trend': None},
        replace=('course',),
        never=_ROW_KEYS),
    Homework: ShareRule(
        share=('title', 'all_day', 'show_end_time', 'start', 'end', 'recurrence_rule', 'exception_dates'),
        reset={'priority': Homework._meta.get_field('priority').default, 'current_grade': gradeutils.as_ungraded,
               'completed': False, 'completed_at': None},
        replace=('category', 'course', 'resources'),
        never=_ROW_KEYS),
    ResourceGroup: ShareRule(
        share=('title',),
        reset={},
        replace=('user',),
        never=_ROW_KEYS + ('shown_on_calendar', 'example_schedule')),
    Resource: ShareRule(
        share=('title', 'website', 'price'),
        reset={'status': Resource._meta.get_field('status').default,
               'condition': Resource._meta.get_field('condition').default},
        replace=('resource_group', 'courses'),
        never=_ROW_KEYS),
}


def resolve_scope(user, course_group_id=None, course_id=None) -> Union[CourseGroup, Course]:
    """
    :param user: The user sharing the schedule.
    :param course_group_id: The id of the user's course group to share, or None to share a course.
    :param course_id: The id of the user's course to share, or None to share a course group.
    :return: The course group or course to share.
    :raises ValidationError: When not exactly one is given, or it isn't the user's.
    """
    if (course_group_id is None) == (course_id is None):
        raise ValidationError({'details': gettext('Provide exactly one of `course_group` or `course`.')},
                              code=errorcodes.SHARE_SCOPE_REQUIRED)

    if course_group_id is not None:
        scope = CourseGroup.objects.for_user(user.pk).filter(pk=course_group_id).first()
        field, scope_id = 'course_group', course_group_id
    else:
        scope = Course.objects.for_user(user.pk).select_related('course_group').filter(pk=course_id).first()
        field, scope_id = 'course', course_id
    if scope is None:
        raise ValidationError({field: gettext('Unresolved `%(field)s` reference `%(id)s`.') % {
            'field': field, 'id': scope_id}},
                              code=errorcodes.UNRESOLVED_REFERENCE)

    return scope


def sanitize_for_share(scope) -> dict:
    """
    Export a course group, or a single course, as a Helium file without sensitive data (see `SHARE_RULES`). A course
    is exported without its course group, so it imports into one of the recipient's.

    :param scope: The course group or course to share.
    :return: The sanitized export.
    """
    if isinstance(scope, CourseGroup):
        course_groups = [scope]
        courses = list(scope.courses.all())
        user = scope.user
    else:
        course_groups = []
        courses = [scope]
        user = scope.course_group.user

    resources = list(shareutils.shared_resources(courses).order_by('pk').prefetch_related('courses'))
    resource_groups = list(ResourceGroup.objects.filter(resources__in=resources).distinct().order_by('pk'))
    categories = list(Category.objects.filter(course__in=courses).order_by('pk'))
    course_schedules = list(CourseSchedule.objects.filter(course__in=courses).order_by('pk'))
    homework = list(Homework.objects.filter(course__in=courses).order_by('pk').prefetch_related('resources'))

    course_group_ids = _synthetic_ids(course_groups)
    course_ids = _synthetic_ids(courses)
    category_ids = _synthetic_ids(categories)
    resource_group_ids = _synthetic_ids(resource_groups)
    resource_ids = _synthetic_ids(resources)

    data = {
        'time_zone': user.settings.time_zone,
        'course_groups': _shared_rows(CourseGroupSerializer, course_groups, course_group_ids),
        'courses': _shared_rows(CourseSerializer, courses, course_ids, lambda course: (
            {'course_group': course_group_ids[course.course_group_id]} if course_groups else {})),
        'course_schedules': _shared_rows(CourseScheduleSerializer, course_schedules, _synthetic_ids(course_schedules),
                                         lambda course_schedule: {'course': course_ids[course_schedule.course_id]}),
        'categories': _shared_rows(CategorySerializer, categories, category_ids,
                                   lambda category: {'course': course_ids[category.course_id]}),
        'resource_groups': _shared_rows(ResourceGroupSerializer, resource_groups, resource_group_ids),
        'resources': _shared_rows(ResourceSerializer, resources, resource_ids, lambda resource: {
            'resource_group': resource_group_ids[resource.resource_group_id],
            'courses': [course_ids[course.pk] for course in resource.courses.all() if course.pk in course_ids]}),
        'homework': _shared_rows(HomeworkSerializer, homework, _synthetic_ids(homework), lambda h: {
            'course': course_ids[h.course_id],
            'category': category_ids.get(h.category_id),
            'resources': [resource_ids[resource.pk] for resource in h.resources.all()]}),
    }

    logger.info(f"Sanitized export of {len(courses)} courses and {len(homework)} homework for user {user.pk}")

    return data


def count_shared_homework(scope) -> int:
    """
    :param scope: The course group or course shared.
    :return: The number of homework a share of `scope` carries, counting a repeating homework once per occurrence,
             as `num_homework` does.
    """
    if isinstance(scope, CourseGroup):
        owner, user, homework = 'course_group', scope.user, Homework.objects.filter(course__course_group=scope)
    else:
        owner, user, homework = 'course', scope.course_group.user, Homework.objects.filter(course=scope)

    return homework.count() + recurrenceservice.get_extra_series_occurrences(user.pk)[owner][scope.pk]


def _synthetic_ids(instances):
    return {instance.pk: index for index, instance in enumerate(instances, start=1)}


def _shared_rows(serializer_class, instances, ids, replaced=lambda instance: {}):
    fields = serializer_class().fields
    rule = SHARE_RULES[serializer_class.Meta.model]

    rows = []
    for instance in instances:
        row = {'id': ids[instance.pk]}
        reset = [(name, value(getattr(instance, name)) if callable(value) else value)
                 for name, value in rule.reset.items()]
        for name, value in [(name, getattr(instance, name)) for name in rule.share] + reset:
            row[name] = None if value is None else fields[name].to_representation(value)
        rows.append({**row, **replaced(instance)})
    return rows
