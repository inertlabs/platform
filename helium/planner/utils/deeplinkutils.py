# Paths are the app's routes (frontend `lib/config/app_router.dart`, checked by `test/config/app_router_test.dart`),
# the two should be kept in parity.

from urllib.parse import urlencode

from django.conf import settings

from helium.common.utils import datetimeutils


def assignment_url(homework, step='details', occurrence_start=None) -> str:
    """
    The deep link that opens ``homework`` in the app, at ``step`` ("details", "reminders" or "attachments"), on the
    occurrence starting at ``occurrence_start`` when given (a repeating one opens on its first otherwise).
    """
    return f'{settings.PROJECT_APP_HOST}/planner/assignment/{homework.pk}/{step}{_occurrence_query(occurrence_start)}'


def event_url(event, step='details', occurrence_start=None) -> str:
    """
    The deep link that opens ``event`` in the app, at ``step`` ("details", "reminders" or "attachments"), on the
    occurrence starting at ``occurrence_start`` when given (a repeating one opens on its first otherwise).
    """
    return f'{settings.PROJECT_APP_HOST}/planner/event/{event.pk}/{step}{_occurrence_query(occurrence_start)}'


def class_url(course) -> str:
    """
    The deep link that opens ``course`` in the app.
    """
    return f'{settings.PROJECT_APP_HOST}/classes/{course.pk}/details'


def class_schedule_url(course) -> str:
    """
    The deep link that opens ``course``'s schedule in the app.
    """
    return f'{settings.PROJECT_APP_HOST}/classes/{course.pk}/schedule'


def note_url(note) -> str:
    """
    The deep link that opens ``note`` in the app.
    """
    return f'{settings.PROJECT_APP_HOST}/notebook/{note.pk}'


def _occurrence_query(occurrence_start) -> str:
    return f'?{urlencode({"occurrence": datetimeutils.as_utc_iso(occurrence_start)})}' if occurrence_start else ''
