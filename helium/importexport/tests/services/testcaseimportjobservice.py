import tempfile
from datetime import timedelta
from unittest import mock

from celery.exceptions import SoftTimeLimitExceeded
from django.core.files.storage import default_storage
from django.test import TestCase, override_settings
from django.utils import timezone

from helium.auth.tests.helpers import userhelper
from helium.common import enums, limits
from helium.importexport.models import ImportJob
from helium.importexport.services import importjobservice, importservice
from helium.importexport.tasks import run_import_job
from helium.importexport.tests.helpers import importjobhelper
from helium.planner.models import Course, Event, Homework, Reminder
from helium.planner.tests.helpers import coursegrouphelper, coursehelper, eventhelper, reminderhelper


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class TestCaseImportJobService(TestCase):
    @mock.patch.object(limits, 'MAX_IMPORT_HOMEWORK', 1)
    @mock.patch.object(limits, 'MAX_IMPORT_EVENTS', 1)
    def test_run_imports_a_backup_over_the_limits_in_full(self):
        # GIVEN
        user = userhelper.given_a_user_exists(time_zone='Asia/Tokyo')
        job = importjobhelper.given_import_job_exists(user)
        file_name = job.file.name

        # WHEN
        job = importjobservice.run(job.pk)

        # THEN
        self.assertEqual(job.status, enums.IMPORT_JOB_FINISHED)
        self.assertIsNotNone(job.started_at)
        self.assertIsNotNone(job.finished_at)
        self.assertEqual(job.imported_counts, job.file_counts)
        self.assertEqual(Homework.objects.for_user(user.pk).count(), 2)
        self.assertEqual({event.start.isoformat() for event in Event.objects.for_user(user.pk)},
                         {'2026-09-02T15:00:00+00:00'})
        self.assertFalse(default_storage.exists(file_name))

    @mock.patch.object(limits, 'MAX_IMPORT_HOMEWORK', 1)
    @mock.patch.object(limits, 'MAX_IMPORT_EVENTS', 1)
    def test_run_imports_a_calendar_as_events_or_into_a_class(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        course = coursehelper.given_course_exists(coursegrouphelper.given_course_group_exists(user))
        jobs = [importjobhelper.given_calendar_import_job_exists(user),
                importjobhelper.given_calendar_import_job_exists(user, course)]

        # WHEN
        as_events, into_class = [importjobservice.run(job.pk) for job in jobs]

        # THEN
        self.assertEqual((as_events.status, into_class.status),
                         (enums.IMPORT_JOB_FINISHED, enums.IMPORT_JOB_FINISHED))
        self.assertEqual((as_events.imported_counts['events'], into_class.imported_counts['homework']), (3, 3))
        self.assertEqual(Event.objects.for_user(user.pk).count(), 3)
        self.assertEqual(Homework.objects.filter(course=course).count(), 3)

    def test_run_does_not_import_a_deleted_class_calendar_as_events(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        course = coursehelper.given_course_exists(coursegrouphelper.given_course_group_exists(user))
        job = importjobhelper.given_calendar_import_job_exists(user, course)
        course.delete()

        # WHEN
        job = importjobservice.run(job.pk)

        # THEN
        self.assertEqual(job.status, enums.IMPORT_JOB_FAILED)
        self.assertIn('was deleted', job.error)
        self.assertFalse(Event.objects.for_user(user.pk).exists())

    def test_task_result_holds_the_outcome(self):
        # GIVEN
        job = importjobhelper.given_import_job_exists(userhelper.given_a_user_exists())

        # WHEN
        result = run_import_job.apply(args=(job.pk,)).get()

        # THEN
        job.refresh_from_db()
        self.assertEqual(result, {'user_id': job.user_id, 'status': 'Finished', 'imported': job.imported_counts})
        self.assertEqual(result['imported']['homework'], 2)

    def test_run_twice_imports_once(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        job = importjobhelper.given_import_job_exists(user)
        importjobservice.run(job.pk)

        # WHEN
        second_run = importjobservice.run(job.pk)

        # THEN
        self.assertIsNone(second_run)
        self.assertEqual(Homework.objects.for_user(user.pk).count(), 2)

    def test_run_with_an_invalid_item_imports_nothing(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        job = importjobhelper.given_import_job_exists(user, backup=importjobhelper.given_backup(event_title=''))
        file_name = job.file.name

        # WHEN
        job = importjobservice.run(job.pk)

        # THEN
        self.assertEqual(job.status, enums.IMPORT_JOB_FAILED)
        self.assertIn('This field may not be blank. (events id 1, title)', job.error)
        self.assertFalse(Course.objects.for_user(user.pk).exists())
        self.assertFalse(default_storage.exists(file_name))

    def test_run_out_of_time_imports_nothing(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        job = importjobhelper.given_import_job_exists(user)

        # WHEN
        with mock.patch.object(importservice, 'recalculate_category_grades_for_course') as recalculate:
            recalculate.apply.side_effect = SoftTimeLimitExceeded
            job = importjobservice.run(job.pk)

        # THEN
        self.assertEqual(job.status, enums.IMPORT_JOB_FAILED)
        self.assertIn('took too long', job.error)
        self.assertFalse(Course.objects.for_user(user.pk).exists())

    def test_run_leaves_other_users_due_reminders_to_be_sent(self):
        # GIVEN
        other_user = userhelper.given_a_user_exists(username='other', email='other@test.com')
        event = eventhelper.given_event_exists(other_user, start=timezone.now() + timedelta(minutes=10))
        reminder = reminderhelper.given_reminder_exists(other_user, type=enums.PUSH, event=event)
        Reminder.objects.filter(pk=reminder.pk).update(start_of_range=timezone.now() - timedelta(seconds=5))
        job = importjobhelper.given_import_job_exists(userhelper.given_a_user_exists())

        # WHEN
        importjobservice.run(job.pk)

        # THEN
        reminder.refresh_from_db()
        self.assertFalse(reminder.sent)

    def test_sweep_fails_stopped_imports_and_deletes_unstarted_ones(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        now = timezone.now()
        stopped = importjobhelper.given_import_job_exists(
            user, status=enums.IMPORT_JOB_RUNNING, started_at=now - timedelta(hours=1))
        running = importjobhelper.given_import_job_exists(user, status=enums.IMPORT_JOB_RUNNING, started_at=now)
        unstarted = importjobhelper.given_import_job_exists(user, status=enums.IMPORT_JOB_READY)
        ImportJob.objects.filter(pk=unstarted.pk).update(
            updated_at=now - timedelta(days=2))

        # WHEN
        failed = importjobservice.sweep()

        # THEN
        self.assertEqual(failed, 1)
        stopped.refresh_from_db()
        running.refresh_from_db()
        self.assertEqual(stopped.status, enums.IMPORT_JOB_FAILED)
        self.assertFalse(stopped.file)
        self.assertEqual(running.status, enums.IMPORT_JOB_RUNNING)
        self.assertFalse(ImportJob.objects.filter(pk=unstarted.pk).exists())
        self.assertFalse(default_storage.exists(unstarted.file.name))
