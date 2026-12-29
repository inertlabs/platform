import json
import logging
import os
from contextlib import contextmanager

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models.signals import post_save
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from helium.common import errorcodes
from helium.common.utils import gradeutils, metricutils
from helium.planner.models import Course, CourseSchedule, Homework, Event, Category
from helium.importexport.services import examplescheduleguardservice, importservice
from helium.planner.services import gradingservice
from helium.importexport.services.scheduleshiftservice import shift_schedule_to_month

logger = logging.getLogger(__name__)

_SUPPRESSED_SIGNALS = frozenset({Course, CourseSchedule, Category, Homework, Event})

_RESOURCES = os.path.join(os.path.dirname(__file__), '..', 'resources')


@contextmanager
def suppress_post_save_signals():
    """
    Skip the per-row grade and reminder recalculations an import makes redundant.

    Swaps the process-wide receiver list, so every thread sees it. Safe only where the caller owns
    the process, as a prefork Celery worker does; never use it to serve a request.
    """
    sender_ids = {id(s) for s in _SUPPRESSED_SIGNALS}
    original_receivers = post_save.receivers
    post_save.receivers = [
        item for item in original_receivers
        if not (isinstance(item[0], tuple) and len(item[0]) >= 2 and item[0][1] in sender_ids)
    ]
    post_save.sender_receivers_cache.clear()
    try:
        yield
    finally:
        post_save.receivers = original_receivers
        post_save.sender_receivers_cache.clear()


def example_schedule_path(language):
    """
    The example schedule written in the given language: ``example_schedule.<language>.json``, falling back to the
    English ``example_schedule.json``.
    """
    translated = os.path.join(_RESOURCES, f'example_schedule.{language}.json')
    return translated if os.path.exists(translated) else os.path.join(_RESOURCES, 'example_schedule.json')


def import_example_schedule(user):
    with open(example_schedule_path(user.settings.language), 'rb') as f:
        json_str = f.read().decode('utf-8')

    try:
        data = json.loads(json_str)

        with transaction.atomic():
            examplescheduleguardservice.promote_modified(user.pk)

            _, imported = importservice.import_user(importservice.request_for(user), data, enforce_limits=False,
                                                    example_schedule=True)

            metricutils.increment("user.import.schedule")

            shift_schedule_to_month(user, -1, imported)

            for category_id in Category.objects.for_user(user.pk).values_list('pk', flat=True):
                gradingservice.recalculate_category_grade(category_id)

            course_group_ids = set()
            for course in (Course.objects.for_user(user.pk)
                           .filter(course_group__example_schedule=True)
                           .select_related('course_group')):
                gradingservice.recalculate_course_grade(
                    course.pk, gradeutils.effective_grade_scale(course.grade_scale,
                                                                course.course_group.grade_scale))
                course_group_ids.add(course.course_group_id)

            for course_group_id in course_group_ids:
                gradingservice.recalculate_course_group_grade(course_group_id)

            user.example_schedule_imported_at = timezone.now()
            if user.example_schedule_first_imported_at is None:
                user.example_schedule_first_imported_at = user.example_schedule_imported_at
            get_user_model().objects.filter(pk=user.pk).update(
                example_schedule_imported_at=user.example_schedule_imported_at,
                example_schedule_first_imported_at=user.example_schedule_first_imported_at)
    except ValueError:
        raise ValidationError({
            'details': gettext('Invalid JSON.')
        }, code=errorcodes.EXAMPLE_SCHEDULE_INVALID)
