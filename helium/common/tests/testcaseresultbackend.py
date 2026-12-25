from celery.app.task import Context
from django.test import TestCase
from django_celery_results.models import TaskResult

from conf.celery import app
from helium.auth.tasks import delete_user, send_password_reset_email


class TestCaseResultBackend(TestCase):
    def _store(self, task, *args):
        app.backend.store_result(task.name, None, 'SUCCESS',
                                 request=Context(task=task.name, args=args, argsrepr=repr(args), kwargsrepr='{}'))
        return TaskResult.objects.get(task_id=task.name)

    def test_arguments_are_kept_only_for_tasks_that_record_them(self):
        # WHEN
        recorded = self._store(delete_user, 5)
        hidden = self._store(send_password_reset_email, 'user@test.com', 'https://heliumedu.test/reset?token=secret')

        # THEN
        self.assertIn('5', recorded.task_args)
        self.assertEqual((hidden.task_name, hidden.status), (send_password_reset_email.name, 'SUCCESS'))
        self.assertIsNone(hidden.task_args)
        self.assertIsNone(hidden.task_kwargs)
