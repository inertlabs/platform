import itertools
import logging
from collections import Counter
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext, ngettext
from rest_framework.exceptions import NotFound, ValidationError

from helium.common import errorcodes, limits
from helium.common.errormessages import changed_on_another_device_message, not_found_message
from helium.common.utils import datetimeutils, gradeutils
from helium.common.utils.validators import join_recurrence_rule, normalize_recurrence_rule_for_user, \
    parse_recurrence_rule, shift_recurrence_rule_for_user
from helium.planner.models import Course, Event, Homework
from helium.planner.services import reminderservice

logger = logging.getLogger(__name__)

_SHARED_FIELDS = ('title', 'all_day', 'show_end_time', 'priority')

#: What an occurrence keeps from its series when it becomes its own item.
_OCCURRENCE_FIELDS = {
    Event: _SHARED_FIELDS + ('user',),
    Homework: _SHARED_FIELDS + ('course', 'category'),
}


def prepare_write(validated_data, user, instance=None):
    """
    Ready an Event or Homework write: an all-day item's start and end move to local midnight, a given rule is
    normalized against the item's start, a moved start moves an unchanged rule and its exceptions with it, and
    clearing the rule collapses its reminder series.

    :param validated_data: The serializer's validated data, updated in place.
    :param user: The item's owner.
    :param instance: The item being updated, or None on create.
    """
    _snap_all_day_bounds(validated_data, user, instance)
    start = validated_data.get('start', instance.start if instance else None)
    if 'recurrence_rule' in validated_data:
        validated_data['recurrence_rule'] = normalize_recurrence_rule_for_user(
            validated_data['recurrence_rule'], start, user) or None
    elif instance is not None and instance.recurrence_rule and start != instance.start:
        validated_data['recurrence_rule'] = shift_recurrence_rule_for_user(
            instance.recurrence_rule, instance.start, start, user)
        if 'exception_dates' not in validated_data:
            validated_data['exception_dates'] = datetimeutils.shift_exception_dates(
                instance.exception_dates, instance.start, start, ZoneInfo(user.settings.time_zone))

    if instance is not None and instance.recurrence_rule and 'recurrence_rule' in validated_data \
            and not validated_data['recurrence_rule']:
        reminderservice.collapse_reminder_series(instance)


def bound_to_course(rule, start, end, all_day, course):
    """
    Return a repeating Homework's ``rule`` ending by its class's last day: a rule without ``COUNT`` or ``UNTIL`` is
    given an ``UNTIL`` at the end of ``course.end_date``.

    :raises ValidationError: if the rule then has no occurrences, or more than ``limits.MAX_OCCURRENCES``
    """
    tz = ZoneInfo(course.get_user().settings.time_zone)
    prefix, parts = parse_recurrence_rule(rule)
    if 'COUNT' not in parts and 'UNTIL' not in parts:
        parts['UNTIL'] = datetimeutils.end_of_day_until(course.end_date, tz)
        rule = join_recurrence_rule(prefix, parts)

    count = sum(1 for _ in itertools.islice(datetimeutils.expand_recurrence(rule, start, end, tz, all_day=all_day),
                                            limits.MAX_OCCURRENCES + 1))
    if count == 0:
        raise ValidationError({'recurrence_rule': gettext("This assignment is after its class ends, so it can't "
                                                          'repeat.')},
                              code=errorcodes.RECURRENCE_RULE_AFTER_CLASS_END)
    if count > limits.MAX_OCCURRENCES:
        raise ValidationError({'recurrence_rule': ngettext('An assignment can repeat at most %(count)s time.',
                                                           'An assignment can repeat at most %(count)s times.',
                                                           limits.MAX_OCCURRENCES) % {
            'count': limits.MAX_OCCURRENCES}}, code=errorcodes.RECURRENCE_RULE_TOO_MANY_OCCURRENCES)
    return rule


def find_occurrence(source, occurrence_start):
    """
    Return the ``(start, end)`` of the occurrence of ``source`` beginning at ``occurrence_start``. An item that
    doesn't repeat has only itself as an occurrence.

    :raises ValidationError: if ``occurrence_start`` is not an occurrence of ``source``, or was already excluded
    """
    if not source.recurrence_rule:
        if occurrence_start != source.start:
            raise ValidationError({'occurrence_start': changed_on_another_device_message(type(source))},
                                  code=errorcodes.OCCURRENCE_NOT_FOUND)
        return source.start, source.end

    first = next(source.occurrences(not_before=occurrence_start), None)
    if first is None or first[0] != occurrence_start:
        raise ValidationError({'occurrence_start': changed_on_another_device_message(type(source))},
                              code=errorcodes.OCCURRENCE_NOT_FOUND)

    return first


def series_bounds_for_occurrence_move(source, occurrence_start, new_start, new_end):
    """
    Return the ``(start, end)`` that moves the whole series of ``source`` the way its occurrence at
    ``occurrence_start`` moved to ``new_start``..``new_end``.

    :raises ValidationError: if ``occurrence_start`` is not an occurrence of the series
    """
    find_occurrence(source, occurrence_start)
    tz = ZoneInfo(source.get_user().settings.time_zone)
    return datetimeutils.shifted_series_bounds(source.start, occurrence_start, new_start, new_end, tz,
                                               all_day=source.all_day)


def detach_occurrence(source, occurrence_start):
    """
    Make one occurrence of a repeating Event or Homework its own item, with the series' content and reminders, and
    leave it out of the series. Reminders that already fired for that occurrence move to the new item. The series
    keeps its note and attachments, unless that was its last remaining occurrence: they then move to the new item
    and the series is deleted.

    :return: The new item.
    :raises NotFound: if ``source`` no longer exists
    :raises ValidationError: if ``source`` does not repeat, or ``occurrence_start`` is not one of its occurrences
    """
    with transaction.atomic():
        source = _lock_series(source)
        start, end = find_occurrence(source, occurrence_start)
        values = {field: getattr(source, field) for field in _OCCURRENCE_FIELDS[type(source)]}
        if isinstance(source, Homework):
            values.update(current_grade=gradeutils.as_ungraded(source.current_grade), completed=False)

        detached = type(source).objects.create(start=start, end=end, **values)
        if isinstance(source, Homework):
            detached.resources.set(source.resources.all())
        reminderservice.move_fired_reminders(source, start, detached)
        reminderservice.clone_reminders(source, detached)
        detached.reminders.filter(sent=False, start_of_range__lte=timezone.now()).update(sent=True, dismissed=True)

        _exclude(source, occurrence_start)

        if next(source.occurrences(), None) is None:
            is_homework = isinstance(source, Homework)
            for note in source.notes_set.all():
                linked = note.homework if is_homework else note.events
                linked.add(detached)
                linked.remove(source)
            source.attachments.update(**{'homework' if is_homework else 'event': detached})
            source.delete()

    logger.info(f"{type(source).__name__} {source.pk} occurrence {occurrence_start.isoformat()} detached to "
                f"{detached.pk} for user {source.get_user().pk}")

    return detached


def repeat_after(source, rule):
    """
    Start a repeating Homework after ``source``, a one-time Homework that is complete or graded and so can't repeat
    itself. The series repeats ``rule`` from ``source``'s start with that first date left out, so ``source`` stays its
    first occurrence. Like a clone, it starts incomplete and ungraded with ``source``'s reminders and resources;
    ``source`` keeps its note and attachments.

    :param rule: The rule, already normalized and bounded to the class.
    :return: The series, or None when ``rule`` has no dates after the first, so ``source`` stays as it is.
    """
    values = {field: getattr(source, field) for field in _OCCURRENCE_FIELDS[Homework]}
    series = Homework(start=source.start, end=source.end, recurrence_rule=rule,
                      exception_dates=[datetimeutils.as_utc_iso(source.start)],
                      current_grade=gradeutils.as_ungraded(source.current_grade), completed=False, **values)
    if next(series.occurrences(), None) is None:
        return None

    with transaction.atomic():
        series.save()
        series.resources.set(source.resources.all())
        reminderservice.clone_reminders(source, series)

    logger.info(f"Homework {source.pk} repeats as {series.pk} for user {source.get_user().pk}")

    return series


def exclude_occurrence(source, occurrence_start):
    """
    Delete one occurrence of a repeating Event or Homework. Deleting its last remaining occurrence deletes the series.

    :return: The series, or None when it was deleted.
    :raises NotFound: if ``source`` no longer exists
    :raises ValidationError: if ``source`` does not repeat, or ``occurrence_start`` is not one of its occurrences
    """
    with transaction.atomic():
        source = _lock_series(source)
        find_occurrence(source, occurrence_start)
        _exclude(source, occurrence_start)
        if next(source.occurrences(), None) is None:
            source.delete()
            return None

    return source


def count_occurrences(items, tz) -> int:
    """
    Count the occurrences of Events or Homework: one each, or each occurrence of a repeating one, its exception dates
    skipped.

    :param items: The Events or Homework.
    :param tz: A `tzinfo`, the user's time zone, to expand repeating ones in.
    """
    return sum(sum(1 for _ in datetimeutils.expand_recurrence(item.recurrence_rule, item.start, item.end, tz,
                                                              all_day=item.all_day,
                                                              exception_dates=item.exception_dates))
               if item.recurrence_rule else 1 for item in items)


def homework_series_occurrences(user_id, tz) -> list:
    """
    Return each of the user's repeating homework as a ``(row, starts)`` pair: its values, and its occurrence starts
    expanded in ``tz``, exception dates skipped.
    """
    series = (Homework.objects.for_user(user_id)
              .filter(recurrence_rule__isnull=False)
              .values('id', 'title', 'start', 'end', 'all_day', 'recurrence_rule', 'exception_dates', 'course_id',
                      'category_id', 'current_grade', 'course__course_group_id'))
    return [(row, [start for start, _ in datetimeutils.expand_recurrence(
        row['recurrence_rule'], row['start'], row['end'], tz, all_day=row['all_day'],
        exception_dates=row['exception_dates'])]) for row in series]


def count_extra_occurrences(series_occurrences) -> dict:
    """
    Count how many occurrences beyond its first each series adds. A repeating series is one row, but `num_homework`
    counts each of its occurrences.

    :param series_occurrences: ``(row, starts)`` pairs, as :func:`homework_series_occurrences` returns them.
    :return: `Counter`s of the added occurrences, keyed `course_group`, `course` and `category`, each by id.
    """
    extra = {'course_group': Counter(), 'course': Counter(), 'category': Counter()}
    for series, starts in series_occurrences:
        extra['course_group'][series['course__course_group_id']] += len(starts) - 1
        extra['course'][series['course_id']] += len(starts) - 1
        extra['category'][series['category_id']] += len(starts) - 1
    return extra


def get_extra_series_occurrences(user_id) -> dict:
    """
    Count how many occurrences beyond its first each of the user's repeating homework adds.

    :param user_id: The user's id.
    :return: As :func:`count_extra_occurrences` returns it.
    """
    time_zone = get_user_model().objects.select_related('settings').get(pk=user_id).settings.time_zone
    return count_extra_occurrences(homework_series_occurrences(user_id, ZoneInfo(time_zone)))


def _lock_series(source):
    if isinstance(source, Homework):
        Course.objects.lock_grades(source.course_id)
    series = type(source).objects.select_for_update().filter(pk=source.pk).first()
    if series is None:
        raise NotFound(not_found_message(type(source)))
    if not series.recurrence_rule:
        raise ValidationError(changed_on_another_device_message(type(series)), code=errorcodes.NOT_REPEATING)

    return series


def _exclude(source, occurrence_start):
    source.exception_dates = [*(source.exception_dates or []), datetimeutils.as_utc_iso(occurrence_start)]
    source.save(update_fields=['exception_dates', 'updated_at'])
    for reminder in source.reminders.active():
        reminder.save()


def _snap_all_day_bounds(validated_data, user, instance):
    if not validated_data.get('all_day', instance.all_day if instance else False):
        return
    start = validated_data.get('start', instance.start if instance else None)
    end = validated_data.get('end', instance.end if instance else None)
    validated_data['start'], validated_data['end'] = datetimeutils.all_day_bounds(start, end,
                                                                                  ZoneInfo(user.settings.time_zone))
