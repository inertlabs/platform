import tempfile
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from helium.auth.tests.helpers import userhelper
from helium.common import enums
from helium.common.utils import redisutils
from helium.importexport.models import ImportJob
from helium.importexport.tests.helpers import importexporthelper, importjobhelper
from helium.planner.models import Homework
from helium.planner.tests.helpers import coursegrouphelper, coursehelper


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(), ADMIN_ENFORCE_2FA=False)
class TestCaseAdmin(TestCase):
    def setUp(self):
        self.user = userhelper.given_a_user_exists()
        self.admin = get_user_model().objects.create_superuser(username='admin', email='admin@heliumedu.com',
                                                               password='test_pass_1!')
        self.client.force_login(self.admin)

        depths = mock.patch.object(redisutils, 'get_celery_queue_depths', return_value={'high': 1, 'low': 2})
        depths.start()
        self.addCleanup(depths.stop)

    def _start(self, job):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse('admin:importexport_importjob_change', args=(job.pk,)),
                                    {'_action_start_import': 'Start import'}, follow=True)

    def test_import_backup_from_the_user_page(self):
        # GIVEN
        add_url = f"{reverse('admin:importexport_importjob_add')}?user={self.user.pk}"

        # WHEN
        user_page = self.client.get(reverse('admin:helium_auth_user_change', args=(self.user.pk,)))
        add_page = self.client.get(add_url)
        confirm_page = self.client.post(add_url, {'file': importjobhelper.given_backup_upload()}, follow=True)

        # THEN
        self.assertContains(user_page, '_action_import_for_user')
        self.assertContains(add_page, reverse('admin:helium_auth_user_change', args=(self.user.pk,)))
        job = ImportJob.objects.get()
        self.assertEqual((job.status, job.created_by, job.user), (enums.IMPORT_JOB_READY, self.admin, self.user))
        self.assertContains(confirm_page, 'Assignments: 2, Events: 2')
        self.assertContains(confirm_page, '_action_start_import')
        self.assertFalse(Homework.objects.exists())

        # WHEN
        response = self._start(job)

        # THEN
        job.refresh_from_db()
        self.assertEqual(job.status, enums.IMPORT_JOB_FINISHED)
        self.assertNotContains(response, '_action_start_import')
        self.assertEqual(Homework.objects.for_user(self.user.pk).count(), 2)

    def test_user_page_action_opens_the_upload_for_that_user(self):
        # GIVEN
        url = reverse('admin:helium_auth_user_change', args=(self.user.pk,))
        form = self.client.get(url).context['adminform'].form
        data = {name: value for name, value in form.initial.items() if value is not None and name in form.fields}
        for prefix in ('oauth_providers', 'push_tokens', 'import_jobs'):
            data |= {f'{prefix}-TOTAL_FORMS': 0, f'{prefix}-INITIAL_FORMS': 0}

        # WHEN
        response = self.client.post(url, {**data, '_action_import_for_user': 'Import'})

        # THEN
        self.assertRedirects(response, f"{reverse('admin:importexport_importjob_add')}?user={self.user.pk}")

    def test_start_twice_imports_once(self):
        # GIVEN
        job = importjobhelper.given_import_job_exists(self.user, status=enums.IMPORT_JOB_READY)

        # WHEN
        self._start(job)
        self._start(job)

        # THEN
        self.assertEqual(Homework.objects.for_user(self.user.pk).count(), 2)

    def test_start_while_another_import_runs_is_refused(self):
        # GIVEN
        importjobhelper.given_import_job_exists(self.user, status=enums.IMPORT_JOB_RUNNING)
        job = importjobhelper.given_import_job_exists(self.user, status=enums.IMPORT_JOB_READY)

        # WHEN
        response = self._start(job)

        # THEN
        job.refresh_from_db()
        self.assertContains(response, 'already queued or running')
        self.assertEqual(job.status, enums.IMPORT_JOB_READY)

    def test_start_while_the_broker_is_down_can_be_tried_again(self):
        # GIVEN
        job = importjobhelper.given_import_job_exists(self.user, status=enums.IMPORT_JOB_READY)

        # WHEN
        with mock.patch('helium.importexport.admin.taskutils.safe_apply_async', return_value=None):
            self._start(job)

        # THEN
        job.refresh_from_db()
        self.assertEqual(job.status, enums.IMPORT_JOB_READY)

    def test_a_file_that_is_not_a_backup_is_refused(self):
        # GIVEN
        url = f"{reverse('admin:importexport_importjob_add')}?user={self.user.pk}"

        for backup, message in (([1], 'look like a Helium backup or a calendar.'),
                                ({'homework': 5}, 'look like a Helium backup or a calendar.'),
                                ({'something': 'else'}, 'There is nothing to import in this file.')):
            with self.subTest(backup=backup):
                # WHEN
                response = self.client.post(url, {'file': importjobhelper.given_backup_upload(backup)})

                # THEN
                self.assertContains(response, message)
                self.assertFalse(ImportJob.objects.exists())

    def test_only_the_users_classes_can_be_chosen(self):
        # GIVEN
        other_user = userhelper.given_a_user_exists(username='other', email='other@test.com')
        course, other_course = [coursehelper.given_course_exists(coursegrouphelper.given_course_group_exists(user))
                                for user in (self.user, other_user)]
        url = f"{reverse('admin:importexport_importjob_add')}?user={self.user.pk}"

        # WHEN
        add_page = self.client.get(url)
        responses = [self.client.post(url, {
            'course': chosen.pk,
            'file': importexporthelper.given_resource_upload('import_generic.ics', 'text/calendar')})
            for chosen in (other_course, course)]

        # THEN
        self.assertEqual(list(add_page.context['adminform'].form.fields['course'].queryset), [course])
        self.assertEqual([response.status_code for response in responses], [200, 302])
        self.assertEqual(ImportJob.objects.get().course, course)

    def test_imports_are_only_reached_through_a_user(self):
        # WHEN
        index = self.client.get(reverse('admin:index'))
        responses = [self.client.get(reverse(f'admin:importexport_importjob_{page}'))
                     for page in ('changelist', 'add')]

        # THEN
        self.assertNotContains(index, reverse('admin:importexport_importjob_changelist'))
        for response in responses:
            self.assertRedirects(response, reverse('admin:helium_auth_user_changelist'))

    def test_import_requires_an_admin(self):
        # GIVEN
        job = importjobhelper.given_import_job_exists(self.user, status=enums.IMPORT_JOB_READY)
        self.client.force_login(self.user)

        # WHEN
        responses = [self.client.get(reverse('admin:importexport_importjob_add')),
                     self.client.post(reverse('admin:importexport_importjob_change', args=(job.pk,)),
                                      {'_action_start_import': 'Start import'})]

        # THEN
        self.assertEqual([response.status_code for response in responses], [302, 302])
        job.refresh_from_db()
        self.assertEqual(job.status, enums.IMPORT_JOB_READY)
