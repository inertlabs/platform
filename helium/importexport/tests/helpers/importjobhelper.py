import json

from django.core.files.uploadedfile import SimpleUploadedFile

from helium.common import enums
from helium.importexport.models import ImportJob
from helium.importexport.services import importjobservice
from helium.importexport.tests.helpers import importexporthelper


def given_backup(homework_count=2, events_count=2, event_title='Study group'):
    start, end = '2026-09-02T15:00:00Z', '2026-09-02T16:00:00Z'
    return {
        'course_groups': [{'id': 1, 'title': 'Fall', 'start_date': '2026-09-01', 'end_date': '2026-12-20',
                           'shown_on_calendar': True}],
        'courses': [{'id': 1, 'title': 'Biology', 'credits': '3', 'start_date': '2026-09-01',
                     'end_date': '2026-12-20', 'course_group': 1}],
        'homework': [{'id': i, 'title': f'Assignment {i}', 'all_day': False, 'show_end_time': True, 'start': start,
                      'end': end, 'priority': 50, 'current_grade': '-1/100', 'completed': False, 'course': 1,
                      'resources': []} for i in range(1, homework_count + 1)],
        'events': [{'id': i, 'title': event_title, 'all_day': False, 'show_end_time': True, 'start': start,
                    'end': end, 'priority': 50} for i in range(1, events_count + 1)],
    }


def given_backup_upload(backup=None, filename='backup.json'):
    return SimpleUploadedFile(filename, json.dumps(backup or given_backup()).encode())


def given_import_job_exists(user, created_by=None, status=enums.IMPORT_JOB_QUEUED, backup=None, **values):
    backup = backup or given_backup()
    values = {'file': given_backup_upload(backup),
              'file_counts': importjobservice.file_counts(backup, user)} | values
    return ImportJob.objects.create(user=user, created_by=created_by, status=status, **values)


def given_calendar_import_job_exists(user, course=None):
    upload = importexporthelper.given_resource_upload('import_generic.ics', content_type='text/calendar')
    counts = importjobservice.file_counts(importjobservice.load(upload), user, course)
    upload.seek(0)
    return given_import_job_exists(user, file=upload, file_counts=counts, course=course)
