import logging

from rest_framework.exceptions import ValidationError

from helium.common import errorcodes, limits
from helium.common.errormessages import import_too_many_events_message, import_too_many_homework_message
from helium.common.utils import metricutils

logger = logging.getLogger(__name__)


def verify_homework_count(count):
    """
    :param count: The number of Homework an import would create, a repeating one counting once.
    :raises ValidationError: When it's more than one import may hold.
    """
    _verify_count('homework', count, limits.MAX_IMPORT_HOMEWORK, import_too_many_homework_message)


def verify_events_count(count, message=import_too_many_events_message):
    """
    :param count: The number of Events an import would create, a repeating one counting once.
    :param message: Builds the error's text from the count and the most allowed.
    :raises ValidationError: When it's more than one import may hold.
    """
    _verify_count('events', count, limits.MAX_IMPORT_EVENTS, message)


def _verify_count(section, count, maximum, message):
    if count <= maximum:
        return

    logger.info(f"Refused an import of {count} {section}, more than the {maximum} allowed.")
    metricutils.increment('user.import.refused', extra_tags=[f'section:{section}'])

    raise ValidationError({section: message(count, maximum)}, code=errorcodes.IMPORT_TOO_LARGE)
