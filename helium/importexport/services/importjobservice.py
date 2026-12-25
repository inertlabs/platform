import codecs
import json
import logging
from datetime import timedelta
from zoneinfo import ZoneInfo

import icalendar
from celery.exceptions import SoftTimeLimitExceeded
from django.conf import settings
from django.db import transaction
from django.http import HttpRequest
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request

from helium.common import enums
from helium.common.services import uploadfileservice
from helium.importexport.models import ImportJob
from helium.importexport.services import icsimportservice, importservice
from helium.planner.models import Course, CourseGroup, Event, Homework, Note, Reminder, Resource
from helium.planner.services import reminderservice

logger = logging.getLogger(__name__)

_CALENDAR_START = b'BEGIN:VCALENDAR'

_UNREADABLE_FILE_MESSAGE = "This doesn't look like a Helium backup or a calendar."
_UNEXPECTED_ERROR_MESSAGE = 'Something went wrong, and nothing was imported.'
_TIMED_OUT_MESSAGE = 'The import took too long, and nothing was imported.'
_STOPPED_MESSAGE = "The import didn't finish, and nothing was imported."

_COUNTED_MODELS = {
    'homework': Homework,
    'events': Event,
    'notes': Note,
    'courses': Course,
    'course_groups': CourseGroup,
    'resources': Resource,
    'reminders': Reminder,
}


class ImportJobStoppedError(Exception):
    """
    The import was deleted, or marked failed, while it ran.
    """


def load(file):
    """
    :param file: A backup or a calendar, or a `.zip` of one.
    :return: The backup's data, or the parsed ``icalendar.Calendar``.
    :raises ValidationError: When the file can't be read as either.
    """
    content = uploadfileservice.read(file)
    try:
        if content.removeprefix(codecs.BOM_UTF8).lstrip()[:len(_CALENDAR_START)].upper() == _CALENDAR_START:
            return icalendar.Calendar.from_ical(content)
        data = json.loads(content.decode('utf-8-sig'))
    except ValueError:
        raise ValidationError(_UNREADABLE_FILE_MESSAGE)

    if not isinstance(data, dict) or not all(isinstance(data.get(section) or [], list) for section in _COUNTED_MODELS):
        raise ValidationError(_UNREADABLE_FILE_MESSAGE)

    return data


def file_counts(data, user, course=None):
    """
    :param data: What `load` returned.
    :param user: The user it's imported for.
    :param course: The Course a calendar's entries are imported into; without one, they're Events.
    :raises ValidationError: When there is nothing to import, or a Course is given for a backup.
    """
    if isinstance(data, icalendar.Calendar):
        entries_count = icsimportservice.count_entries(data, ZoneInfo(user.settings.time_zone))
        counts = {section: 0 for section in _COUNTED_MODELS} | {'homework' if course else 'events': entries_count}
        is_empty = not entries_count
    elif course:
        raise ValidationError('Only a calendar (.ics) can be imported into a class.')
    else:
        counts = {section: len(data.get(section) or []) for section in _COUNTED_MODELS}
        is_empty = not any(isinstance(rows, list) and rows for rows in data.values())

    if is_empty:
        raise ValidationError('There is nothing to import in this file.')

    return counts


def account_counts(user_id):
    return {section: model.objects.for_user(user_id).count() for section, model in _COUNTED_MODELS.items()}


def has_active_job(user_id):
    return ImportJob.objects.filter(user_id=user_id,
                                    status__in=(enums.IMPORT_JOB_QUEUED, enums.IMPORT_JOB_RUNNING)).exists()


def queue(job_id):
    """
    :return: Whether the import was still ready to start.
    """
    return bool(_move(job_id, enums.IMPORT_JOB_READY, enums.IMPORT_JOB_QUEUED))


def unqueue(job_id):
    _move(job_id, enums.IMPORT_JOB_QUEUED, enums.IMPORT_JOB_READY)


def run(job_id):
    """
    Import a queued file, all of it or nothing.

    :return: The import once it ended, or `None` when it wasn't queued.
    """
    if not _move(job_id, enums.IMPORT_JOB_QUEUED, enums.IMPORT_JOB_RUNNING, started_at=timezone.now()):
        logger.info(f'Import job {job_id} is not queued. Nothing to do.')
        return None

    job = ImportJob.objects.select_related('user__settings', 'course').get(pk=job_id)

    try:
        _import(job)
    except ImportJobStoppedError:
        logger.warning(f'Import job {job_id} was stopped while it ran.')
        return None
    except importservice.ImportRowValidationError as error:
        logger.info(f'Import job {job_id} was refused.')
        _fail(job, enums.IMPORT_JOB_RUNNING, '\n'.join(
            f"{message} ({row['section']} id {row['id']}, {row['field'] or 'whole item'})"
            for message, row in zip(error_messages(error.detail), error.row_errors)))
    except ValidationError as error:
        logger.info(f'Import job {job_id} was refused.')
        _fail(job, enums.IMPORT_JOB_RUNNING, '\n'.join(error_messages(error.detail)))
    except SoftTimeLimitExceeded:
        logger.error(f'Import job {job_id} ran out of time.')
        _fail(job, enums.IMPORT_JOB_RUNNING, _TIMED_OUT_MESSAGE)
    except Exception:
        logger.error(f'Import job {job_id} failed.', exc_info=True)
        _fail(job, enums.IMPORT_JOB_RUNNING, _UNEXPECTED_ERROR_MESSAGE)
    else:
        _delete_file(job)
        reminderservice.process_push_reminders(True, user_id=job.user_id)

    job.refresh_from_db()
    return job


def sweep():
    """
    Fail the imports whose worker stopped or that never started, and delete the ones nobody started.

    :return: How many imports it failed.
    """
    now = timezone.now()
    running_cutoff = now - timedelta(seconds=settings.IMPORT_JOB_TASK_TIME_LIMIT * 2)
    expiry_cutoff = now - timedelta(days=1)

    ImportJob.objects.filter(status=enums.IMPORT_JOB_READY, updated_at__lt=expiry_cutoff).delete()

    stopped = (list(ImportJob.objects.filter(status=enums.IMPORT_JOB_RUNNING, started_at__lt=running_cutoff))
               + list(ImportJob.objects.filter(status=enums.IMPORT_JOB_QUEUED, updated_at__lt=expiry_cutoff)))

    return sum(_fail(job, job.status, _STOPPED_MESSAGE) for job in stopped)


def error_messages(detail):
    if isinstance(detail, dict):
        detail = detail.values()
    elif not isinstance(detail, list):
        return [str(detail)]

    return [message for item in detail for message in error_messages(item)]


def _import(job):
    request = Request(HttpRequest(), parser_context={'kwargs': {}})
    request.user = job.user

    data = load(job.file)

    with transaction.atomic():
        if isinstance(data, icalendar.Calendar):
            imported_counts = _import_calendar(request, job, data)
        else:
            imported_counts = _import_backup(request, data)

        # Saved with the import, so a finished import is always marked finished and a failed one never is
        if not _move(job.pk, enums.IMPORT_JOB_RUNNING, enums.IMPORT_JOB_FINISHED, finished_at=timezone.now(),
                     imported_counts=imported_counts):
            raise ImportJobStoppedError()


def _import_backup(request, data):
    counts, imported = importservice.import_user(request, data, enforce_limits=False)
    reminders_count, notes_count = counts[-2:]

    return {
        'homework': len(imported.homework_remap),
        'events': len(imported.event_remap),
        'notes': notes_count,
        'courses': len(imported.course_remap),
        'course_groups': len(imported.course_group_remap),
        'resources': len(imported.resource_remap),
        'reminders': reminders_count,
    }


def _import_calendar(request, job, calendar):
    if job.course is None and job.file_counts['homework']:
        raise ValidationError('The class to import into was deleted.')

    icsimportservice.import_ics(
        request, calendar,
        target_type=icsimportservice.TARGET_COURSE if job.course else icsimportservice.TARGET_EVENTS,
        course_id=job.course_id, enforce_limits=False)

    return file_counts(calendar, job.user, job.course)


def _fail(job, from_status, error):
    failed = _move(job.pk, from_status, enums.IMPORT_JOB_FAILED, finished_at=timezone.now(), error=error)
    if failed:
        _delete_file(job)
    return failed


def _delete_file(job):
    try:
        job.file.delete(save=False)
    except Exception:
        logger.error(f'The file of import job {job.pk} could not be deleted.', exc_info=True)
        return
    ImportJob.objects.filter(pk=job.pk).update(file='')


def _move(job_id, from_status, to_status, **values):
    return ImportJob.objects.filter(pk=job_id, status=from_status).update(status=to_status,
                                                                          updated_at=timezone.now(), **values)
