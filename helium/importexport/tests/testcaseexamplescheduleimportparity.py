import json
from unittest import mock
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APITestCase

from helium.auth.tests.helpers import userhelper
from helium.feed.models import ExternalCalendar
from helium.importexport.services import examplescheduleimportservice
from helium.importexport.tasks import import_example_schedule
from helium.importexport.tests.helpers import exampleschedulehelper
from helium.planner.models import Course, CourseGroup, CourseSchedule, Event, Homework, Reminder, Resource, \
    ResourceGroup
from helium.planner.tasks import recalculate_category_grades_for_course
from helium.planner.tests.helpers import resourcegrouphelper, resourcehelper


class TestCaseExampleScheduleImportPaths(APITestCase):
    def setUp(self):
        self.enterContext(mock.patch('helium.auth.services.authservice.send_analytics_event.apply_async'))
        self.enterContext(mock.patch('helium.auth.services.authservice.metricutils.timing'))

    def given_a_user(self, time_zone=None):
        user = userhelper.given_a_user_exists(time_zone=time_zone)
        exampleschedulehelper.given_example_import_allowed(user)
        self.client.force_authenticate(user)
        return user

    def import_in_worker(self, user):
        import_example_schedule.apply(args=(user.pk,), throw=True)

    def import_in_request(self, user):
        response = exampleschedulehelper.post_import_example_schedule(self.client)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

    def import_paths(self):
        return (('worker', self.import_in_worker), ('request', self.import_in_request))

    def example_resource_group_title(self):
        with open(examplescheduleimportservice.example_schedule_path('en'), encoding='utf-8') as f:
            return json.load(f)['resource_groups'][0]['title']

    def test_example_schedule_imports_in_every_language(self):
        for language, _ in settings.LANGUAGES:
            with self.subTest(language=language):
                # GIVEN
                get_user_model().objects.all().delete()
                user = self.given_a_user()
                user.settings.language = language
                user.settings.save()
                with open(examplescheduleimportservice.example_schedule_path(language), encoding='utf-8') as f:
                    data = json.load(f)

                # WHEN
                self.import_in_worker(user)

                # THEN
                for section, model in (('courses', Course), ('homework', Homework), ('events', Event)):
                    self.assertEqual(sorted(model.objects.for_user(user.pk).values_list('title', flat=True)),
                                     sorted(row['title'] for row in data[section]))

    def test_clear_right_after_import_deletes_everything_once_commit_callbacks_run(self):
        for path, import_schedule in self.import_paths():
            with self.subTest(path=path):
                # GIVEN
                get_user_model().objects.all().delete()
                user = self.given_a_user()
                with self.captureOnCommitCallbacks(execute=True):
                    import_schedule(user)

                # WHEN
                with self.captureOnCommitCallbacks(execute=True):
                    response = exampleschedulehelper.delete_example_schedule(self.client)

                # THEN
                self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
                self.assertEqual(sum(exampleschedulehelper.count_rows_by_model(user).values()), 0,
                                 msg=f'{path}: work done after the import commits must not read as an edit')

    def test_students_own_resource_group_with_the_same_title_stays_separate_and_survives_clear(self):
        for path, import_schedule in self.import_paths():
            with self.subTest(path=path):
                # GIVEN
                get_user_model().objects.all().delete()
                user = self.given_a_user()
                own_group = resourcegrouphelper.given_resource_group_exists(
                    user, title=self.example_resource_group_title())
                own_resource = resourcehelper.given_resource_exists(own_group)

                # WHEN
                with self.captureOnCommitCallbacks(execute=True):
                    import_schedule(user)

                # THEN
                self.assertEqual(list(Resource.objects.filter(resource_group=own_group)), [own_resource],
                                 msg=f'{path}: the example adds nothing to the student\'s own group')
                example_group = ResourceGroup.objects.get(title=own_group.title, example_schedule=True)
                self.assertNotEqual(example_group.pk, own_group.pk)
                self.assertTrue(Resource.objects.filter(resource_group=example_group).exists())

                # WHEN
                with self.captureOnCommitCallbacks(execute=True):
                    exampleschedulehelper.delete_example_schedule(self.client)

                # THEN
                self.assertEqual(list(ResourceGroup.objects.for_user(user.pk)), [own_group])
                self.assertEqual(list(Resource.objects.for_user(user.pk)), [own_resource])

    def test_failed_import_saves_nothing_and_keeps_the_earlier_example_flagged(self):
        for path, import_schedule in self.import_paths():
            with self.subTest(path=path):
                # GIVEN
                get_user_model().objects.all().delete()
                user = self.given_a_user()
                earlier = exampleschedulehelper.given_example_schedule_exists(user)
                earlier.course.title = '🧪 Edited Course'
                earlier.course.save()
                exampleschedulehelper.given_example_import_allowed(user)
                counts = exampleschedulehelper.count_rows_by_model(user)
                stamps = (user.example_schedule_imported_at, user.example_schedule_first_imported_at)

                # WHEN
                with mock.patch.object(Reminder, 'save', side_effect=RuntimeError('import failed')):
                    with self.assertRaises(RuntimeError):
                        import_schedule(user)

                # THEN
                user.refresh_from_db()
                self.assertEqual(exampleschedulehelper.count_rows_by_model(user), counts,
                                 msg=f'{path}: a failed import saves nothing')
                self.assertEqual((user.example_schedule_imported_at, user.example_schedule_first_imported_at),
                                 stamps)
                self.assertTrue(CourseGroup.objects.get(pk=earlier.course_group.pk).example_schedule,
                                msg=f'{path}: the earlier example is only handed to the student if the import saves')

    def test_example_import_counts_one_schedule_import(self):
        for path, import_schedule in self.import_paths():
            with self.subTest(path=path):
                # GIVEN
                get_user_model().objects.all().delete()
                user = self.given_a_user()

                # WHEN
                with mock.patch('helium.common.utils.metricutils.increment') as increment:
                    with self.captureOnCommitCallbacks(execute=True):
                        import_schedule(user)

                # THEN
                self.assertEqual([call for call in increment.call_args_list
                                  if call.args and call.args[0] == 'user.import.schedule'],
                                 [mock.call('user.import.schedule')], msg=path)

    def test_example_import_queues_no_background_grade_recalculation(self):
        for path, import_schedule in self.import_paths():
            with self.subTest(path=path):
                # GIVEN
                get_user_model().objects.all().delete()
                user = self.given_a_user()

                # WHEN
                with mock.patch.object(recalculate_category_grades_for_course, 'apply_async') as apply_async:
                    with self.captureOnCommitCallbacks(execute=True):
                        import_schedule(user)

                # THEN
                apply_async.assert_not_called()

    def test_example_import_does_not_fetch_its_external_calendar(self):
        for path, import_schedule in self.import_paths():
            with self.subTest(path=path):
                # GIVEN
                get_user_model().objects.all().delete()
                user = self.given_a_user()

                # WHEN
                with mock.patch('helium.feed.services.icalexternalcalendarservice.urlopen_secure') as urlopen:
                    import_schedule(user)

                # THEN
                urlopen.assert_not_called()
                self.assertEqual(ExternalCalendar.objects.for_user(user.pk).count(), 1)

    def _local_times_after_worker_import(self, time_zone):
        get_user_model().objects.all().delete()
        user = self.given_a_user(time_zone)
        self.import_in_worker(user)

        user_tz = ZoneInfo(time_zone)
        course = Course.objects.get(title='Fundamentals of Programming 💻')
        homework = Homework.objects.filter(course=course, all_day=False).order_by('start').first()
        homework_days = sorted((item.title, (item.start.astimezone(user_tz).date() - item.course.start_date).days)
                               for item in Homework.objects.select_related('course'))
        event_weekdays = sorted((event.title, event.start.astimezone(user_tz).weekday())
                                for event in Event.objects.all())
        return (CourseSchedule.objects.get(course=course).mon_start_time, homework.start.astimezone(user_tz).time(),
                homework_days, event_weekdays)

    def test_worker_import_lands_at_the_same_local_times_and_days_in_every_zone(self):
        # GIVEN / WHEN
        los_angeles = self._local_times_after_worker_import('America/Los_Angeles')
        auckland = self._local_times_after_worker_import('Pacific/Auckland')

        # THEN
        self.assertEqual(los_angeles, auckland,
                         msg='the example schedule reads the same wall clock and days in every zone')
        self.assertEqual(los_angeles[1], los_angeles[0], msg='an assignment authored at class time stays there')
