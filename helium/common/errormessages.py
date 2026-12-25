import math

from django.conf import settings
from django.utils.formats import number_format
from django.utils.translation import gettext, gettext_lazy, ngettext, pgettext

EMAIL_IN_USE_MESSAGE = gettext_lazy("That email is already in use. Try signing in instead.")
EMAIL_IN_USE_SIGNED_IN_MESSAGE = gettext_lazy("That email is already in use.")

EXCEPTION_DATES_OUT_OF_RANGE_MESSAGE = gettext_lazy('Cancellations must fall within the dates.')
EXCEPTION_DATES_OUTSIDE_CLASS_MESSAGE = gettext_lazy("Cancellations must fall within the class's dates.")
EXCEPTION_DATES_OUTSIDE_GROUP_MESSAGE = gettext_lazy("Holidays & Breaks must fall within the term's dates.")
EXCEPTION_DATES_OUTSIDE_SCHEDULE_MESSAGE = gettext_lazy("Cancellations must fall within the schedule's dates.")

WAIT_AND_TRY_AGAIN_MESSAGE = gettext_lazy('Please wait a moment and try again.')

RESET_LINK_INVALID_MESSAGE = gettext_lazy('This reset link is invalid or has expired. Please request a new one.')

SIGN_IN_TO_CONTINUE_MESSAGE = gettext_lazy('Please sign in to continue.')

VERIFICATION_CODE_INVALID_MESSAGE = gettext_lazy("That code doesn't look right. Please check and try again.")

_IMPORT_SECTION_ITEM_NAMES = {
    'external_calendars': gettext_lazy('External calendar'),
    'course_groups': gettext_lazy('Term'),
    'courses': gettext_lazy('Class'),
    'course_schedules': gettext_lazy('Class schedule'),
    'categories': gettext_lazy('Category'),
    'resource_groups': gettext_lazy('Group'),
    'resources': gettext_lazy('Resource'),
    'events': gettext_lazy('Event'),
    'homework': gettext_lazy('Assignment'),
    'reminders': gettext_lazy('Reminder'),
    'notes': gettext_lazy('Note'),
}


def admin_allowed_email_error() -> str:
    """
    The message shown when an admin email falls outside ADMIN_ALLOWED_DOMAINS.
    """
    return pgettext('admin', 'Admin email must be within an allowed domain (%(domains)s).') % {
        'domains': ', '.join(settings.ADMIN_ALLOWED_DOMAINS)}


def attachment_type_not_allowed_message(name) -> str:
    return gettext('Attachment "%(name)s" file type is not allowed.') % {'name': name}


def category_title_duplicate_message(title) -> str:
    return gettext('This class already has a category named "%(title)s".') % {'title': title}


def not_found_message(model) -> str:
    return {
        'course': gettext('Class not found.'),
        'coursegroup': gettext('Term not found.'),
        'resource': gettext('Resource not found.'),
        'resourcegroup': gettext('Group not found.'),
    }.get(model._meta.model_name, gettext('Item not found.'))


def changed_on_another_device_message(model) -> str:
    return {
        'event': gettext('This event was changed on another device.'),
        'homework': gettext('This assignment was changed on another device.'),
    }[model._meta.model_name]


def oauth_sign_in_failed_message(provider_name) -> str:
    return gettext('Sign in with %(provider)s failed. Please try again.') % {'provider': provider_name}


def throttled_message(wait) -> str:
    if wait is None:
        return gettext('Too many attempts. Try again later.')

    minutes = math.ceil(int(wait) / 60)
    if minutes <= 1:
        return gettext('Too many attempts. Try again in a minute.')
    if minutes < 60:
        return ngettext('Too many attempts. Try again in %(count)s minute.',
                        'Too many attempts. Try again in %(count)s minutes.', minutes) % {'count': minutes}

    hours = (minutes + 30) // 60
    if hours == 1:
        return gettext('Too many attempts. Try again in about an hour.')
    return ngettext('Too many attempts. Try again in about %(count)s hour.',
                    'Too many attempts. Try again in about %(count)s hours.', hours) % {'count': hours}


def import_row_message(section, title, error) -> str:
    item = _IMPORT_SECTION_ITEM_NAMES[section]
    if title:
        return gettext('%(item)s "%(title)s": %(error)s') % {'item': item, 'title': title, 'error': error}
    return gettext('%(item)s: %(error)s') % {'item': item, 'error': error}


def import_too_many_homework_message(count, maximum) -> str:
    return gettext('This file has %(count)s assignments, but Helium can only import up to %(max)s at a time.') % {
        'count': _grouped(count), 'max': _grouped(maximum)}


def import_too_many_events_message(count, maximum) -> str:
    return gettext('This file has %(count)s events, but Helium can only import up to %(max)s at a time.') % {
        'count': _grouped(count), 'max': _grouped(maximum)}


def import_calendar_too_many_events_message(count, maximum) -> str:
    return gettext('This calendar has %(count)s events, but Helium can only import up to %(max)s at a time. We '
                   'recommend using an External Calendar for this instead.') % {
        'count': _grouped(count), 'max': _grouped(maximum)}


def _grouped(number) -> str:
    return number_format(number, use_l10n=True, force_grouping=True)


def titled_message(title, error) -> str:
    return gettext('"%(title)s": %(error)s') % {'title': title, 'error': error}
