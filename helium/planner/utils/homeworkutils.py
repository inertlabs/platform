from datetime import datetime
from typing import Optional

from django.db.models import QuerySet
from django.utils import timezone

from helium.common.utils import datetimeutils
from helium.planner.services import recurrenceservice

OVERDUE_FIELDS = ('completed', 'start', 'end', 'all_day', 'show_end_time', 'recurrence_rule', 'exception_dates')


def is_overdue(completed, start, end, all_day, show_end_time, now, start_of_today) -> bool:
    """
    Whether a homework, or an occurrence of one, is overdue at `now`: incomplete, and past due. A timed one is due at
    its `end` when it shows one, otherwise at its `start`; an all-day one by the end of its last day.

    :param completed: Whether the homework is completed.
    :param start: The aware start.
    :param end: The aware end; an all-day homework's is the midnight after its last day.
    :param all_day: Whether the homework is all-day.
    :param show_end_time: Whether the homework shows its end, making it the due time.
    :param now: The aware moment to judge at.
    :param start_of_today: The start of the day `now` falls on, in the user's time zone.
    """
    if completed:
        return False
    if all_day:
        return start < start_of_today and end <= now
    return (end if show_end_time else start) < now


def split_occurrences_by_overdue(homework, tz, now) -> tuple[list, bool]:
    """
    Judge each occurrence of a homework by :func:`is_overdue`; a one-time homework is its one occurrence. Exception
    dates are skipped, and a series is expanded only up to its first occurrence after `now`, since none from there on
    is overdue.

    :param homework: The homework's :data:`OVERDUE_FIELDS`, as a dict.
    :param tz: A `tzinfo`, the user's time zone.
    :param now: The aware moment to judge at.
    :return: The starts of its overdue occurrences, and whether any occurrence isn't overdue.
    """
    start_of_today = datetimeutils.local_midnight_as_utc(now.astimezone(tz).date(), tz)
    if homework['recurrence_rule']:
        occurrences = datetimeutils.expand_recurrence(homework['recurrence_rule'], homework['start'], homework['end'],
                                                      tz, all_day=homework['all_day'],
                                                      exception_dates=homework['exception_dates'])
    else:
        occurrences = [(homework['start'], homework['end'])]

    overdue_starts, any_not_overdue = [], False
    for start, end in occurrences:
        if start > now:
            return overdue_starts, True
        if is_overdue(homework['completed'], start, end, homework['all_day'], homework['show_end_time'], now,
                      start_of_today):
            overdue_starts.append(start)
        else:
            any_not_overdue = True
    return overdue_starts, any_not_overdue


def next_due_occurrence(homework, tz, now) -> Optional[datetime]:
    """
    The start of the first occurrence of a repeating homework that isn't overdue at `now`, by :func:`is_overdue`, or,
    once every occurrence is, the start of its last. Exception dates are skipped.

    :param homework: A repeating Homework.
    :param tz: A `tzinfo`, the user's time zone.
    :param now: The aware moment to judge at.
    :return: The aware UTC start, or None when the series has no occurrence.
    """
    start_of_today = datetimeutils.local_midnight_as_utc(now.astimezone(tz).date(), tz)
    last_start = None
    for start, end in datetimeutils.expand_recurrence(homework.recurrence_rule, homework.start, homework.end, tz,
                                                      all_day=homework.all_day,
                                                      exception_dates=homework.exception_dates):
        if not is_overdue(False, start, end, homework.all_day, homework.show_end_time, now,
                          start_of_today):
            return start
        last_start = start
    return last_start


def overdue(queryset, tz, overdue=True) -> QuerySet:
    """
    Restrict `queryset` to homework that is overdue now (or, with `overdue` false, that isn't), by
    :func:`is_overdue`. A repeating homework is judged by each occurrence, so one with occurrences of both kinds
    matches both.

    :param queryset: The homework to restrict.
    :param tz: A `tzinfo`, the user's time zone.
    :param overdue: Whether to keep the homework that is overdue, or the homework that isn't.
    """
    now = timezone.now()
    return queryset.filter(pk__in=[
        row['id'] for row in queryset.values('id', *OVERDUE_FIELDS)
        if split_occurrences_by_overdue(row, tz, now)[0 if overdue else 1]])


def num_homework(context, obj, owner) -> int:
    """
    The annotated homework count of `obj`, counting a repeating homework once per occurrence.

    :param context: The serializer's context, with the `request`.
    :param obj: A course group, course or category, annotated with `annotated_num_homework`.
    :param owner: `course_group`, `course` or `category`, naming what `obj` is.
    :return: The count, or 0 when `obj` isn't annotated, as a newly created one has no homework.
    """
    if not hasattr(obj, 'annotated_num_homework'):
        return 0
    if 'extra_series_occurrences' not in context:
        context['extra_series_occurrences'] = recurrenceservice.get_extra_series_occurrences(
            context['request'].user.pk)
    return obj.annotated_num_homework + context['extra_series_occurrences'][owner][obj.pk]
