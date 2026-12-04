import datetime
import json

from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from helium.auth.tests.helpers import userhelper
from helium.common import enums
from helium.importexport.tests.helpers import sharelinkhelper
from helium.planner.models import CourseGroup, Course, Homework, Resource, ResourceGroup
from helium.planner.tests.helpers import categoryhelper, coursegrouphelper, coursehelper, courseschedulehelper, \
    homeworkhelper, resourcegrouphelper, resourcehelper


class TestCaseSharedScheduleViews(APITestCase):
    def _given_a_publishers_course(self, grade_scale_template=None):
        publisher = userhelper.given_a_user_exists(username='publisher', email='publisher@school.edu',
                                                   time_zone='America/Chicago')
        course_group = coursegrouphelper.given_course_group_exists(publisher, start_date=datetime.date(2026, 1, 5),
                                                                   end_date=datetime.date(2026, 5, 8))
        course = coursehelper.given_course_exists(course_group, start_date=datetime.date(2026, 1, 5),
                                                  end_date=datetime.date(2026, 5, 8),
                                                  grade_scale_template=grade_scale_template)
        courseschedulehelper.given_course_schedule_exists(course)
        category = categoryhelper.given_category_exists(course, weight=40)
        resource = resourcehelper.given_resource_exists(resourcegrouphelper.given_resource_group_exists(publisher),
                                                        courses=[course])
        homeworkhelper.given_homework_exists(course, category=category, resources=[resource], completed=True,
                                             current_grade='90/100',
                                             start=datetime.datetime(2026, 2, 2, 16, tzinfo=datetime.timezone.utc),
                                             end=datetime.datetime(2026, 2, 2, 17, tzinfo=datetime.timezone.utc))
        return publisher, course_group, course

    def test_preview_share_requires_sign_in(self):
        # GIVEN
        publisher, course_group, course = self._given_a_publishers_course()
        shared = sharelinkhelper.given_sharing(course)

        # WHEN
        response = self.client.get(reverse('importexport_share_detail',
                                           kwargs={'share_token': shared.share_token}))

        # THEN
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_preview_share_returns_what_importing_adds(self):
        # GIVEN
        publisher, course_group, course = self._given_a_publishers_course()
        shared = sharelinkhelper.given_sharing(course)
        userhelper.given_a_user_exists_and_is_authenticated(self.client)

        # WHEN
        response = self.client.get(reverse('importexport_share_detail',
                                           kwargs={'share_token': shared.share_token}))

        # THEN
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['scope'], 'course')
        schedule = response.data['schedule']
        self.assertEqual(schedule['courses'][0]['teacher_email'], course.teacher_email)
        self.assertEqual(len(schedule['homework']), 1)
        self.assertNotIn('publisher@school.edu', json.dumps(schedule))

    def test_preview_your_own_share(self):
        # GIVEN
        publisher, course_group, course = self._given_a_publishers_course()
        shared = sharelinkhelper.given_sharing(course_group)
        userhelper.reauthenticate(self.client, publisher)

        # WHEN
        response = self.client.get(reverse('importexport_share_detail',
                                           kwargs={'share_token': shared.share_token}))

        # THEN
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['scope'], 'course_group')

    def test_import_your_own_share_is_refused(self):
        # GIVEN
        publisher, course_group, course = self._given_a_publishers_course()
        shared = sharelinkhelper.given_sharing(course)
        userhelper.reauthenticate(self.client, publisher)

        for query in ({'course_group': course_group.pk}, {'course_group': course_group.pk, 'dry_run': 'true'}):
            # WHEN
            response = sharelinkhelper.post_import_share(self.client, shared.share_token, **query)

            # THEN
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertEqual([error['code'] for error in response.json()], ['share_own'])
            self.assertEqual(Course.objects.count(), 1)

    def test_a_disabled_or_rotated_link_looks_the_same_as_one_that_never_existed(self):
        # GIVEN
        publisher, course_group, course = self._given_a_publishers_course()
        disabled = sharelinkhelper.given_sharing(course, share_enabled=False)
        rotated = sharelinkhelper.given_sharing(course_group)
        rotated_token = rotated.share_token
        CourseGroup.objects.filter(pk=rotated.pk).update(share_token='b' * 32)
        userhelper.given_a_user_exists_and_is_authenticated(self.client)

        def comparable(response):
            per_request = ('X-Request-ID', 'Date', 'Request-Metric-Start', 'Request-Metric-Millis')
            return (response.status_code, response.content,
                    {key: value for key, value in response.headers.items() if key not in per_request})

        def preview(token):
            return comparable(self.client.get(reverse('importexport_share_detail', kwargs={'share_token': token})))

        def import_share(token):
            return comparable(sharelinkhelper.post_import_share(self.client, token))

        for request in (preview, import_share):
            with self.subTest(request=request.__name__):
                # WHEN
                never_existed = request('a' * 32)
                responses = [request(disabled.share_token), request(rotated_token)]

                # THEN
                self.assertEqual(never_existed[0], status.HTTP_404_NOT_FOUND)
                for response in responses:
                    self.assertEqual(response, never_existed)
        self.assertEqual(Course.objects.count(), 1)

    def test_import_a_shared_course_into_an_existing_group(self):
        # GIVEN
        publisher, course_group, course = self._given_a_publishers_course()
        shared = sharelinkhelper.given_sharing(course)
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client, time_zone='America/Chicago')
        group = coursegrouphelper.given_course_group_exists(user)

        # WHEN
        response = sharelinkhelper.post_import_share(self.client, shared.share_token, course_group=group.pk)

        # THEN
        self.assertEqual(response.status_code, status.HTTP_200_OK, msg=response.data)
        self.assertEqual(response.data['courses'], 1)
        self.assertEqual(response.data['course_groups'], 0)
        copy = Course.objects.get(course_group=group)
        self.assertEqual(copy.title, course.title)
        self.assertEqual(copy.schedules.count(), 1)
        homework = Homework.objects.get(course=copy)
        self.assertFalse(homework.completed, msg='every assignment imports not done, past-due ones included')
        self.assertEqual(homework.current_grade, enums.UNGRADED)
        self.assertEqual(homework.category.weight, 40)
        self.assertEqual(homework.resources.get().resource_group.user, user)
        self.assertEqual(list(Resource.objects.get(resource_group__user=user).courses.all()), [copy])

    def test_import_a_shared_course_needs_a_group(self):
        # GIVEN
        publisher, course_group, course = self._given_a_publishers_course()
        shared = sharelinkhelper.given_sharing(course)
        userhelper.given_a_user_exists_and_is_authenticated(self.client)

        # WHEN
        response = sharelinkhelper.post_import_share(self.client, shared.share_token)

        # THEN
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('course_group', response.data)
        self.assertEqual(Course.objects.count(), 1)

    def test_import_a_shared_group_always_creates_a_new_group(self):
        # GIVEN
        publisher, course_group, course = self._given_a_publishers_course()
        shared = sharelinkhelper.given_sharing(course_group)
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        existing = coursegrouphelper.given_course_group_exists(user, title='Mine')

        # WHEN
        response = sharelinkhelper.post_import_share(self.client, shared.share_token, course_group=existing.pk)

        # THEN
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['course_groups'], 1)
        self.assertFalse(existing.courses.exists())
        copy = CourseGroup.objects.get(user=user, title=course_group.title)
        self.assertEqual(copy.grade_scale, course_group.grade_scale)

    def test_import_a_shared_group_gives_the_copies_their_own_links_with_sharing_off(self):
        # GIVEN
        publisher, course_group, course = self._given_a_publishers_course()
        shared = sharelinkhelper.given_sharing(course_group)
        sharelinkhelper.given_sharing(course)
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)

        # WHEN
        sharelinkhelper.post_import_share(self.client, shared.share_token)

        # THEN
        copies = [CourseGroup.objects.get(user=user), Course.objects.get(course_group__user=user)]
        for copy in copies:
            self.assertFalse(copy.share_enabled)
            self.assertNotIn(copy.share_token, (course_group.share_token, course.share_token))

    def test_import_the_same_link_twice_adds_two_copies(self):
        # GIVEN
        publisher, course_group, course = self._given_a_publishers_course()
        shared = sharelinkhelper.given_sharing(course)
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        group = coursegrouphelper.given_course_group_exists(user)

        # WHEN
        for _ in range(2):
            sharelinkhelper.post_import_share(self.client, shared.share_token, course_group=group.pk)

        # THEN
        self.assertEqual(group.courses.count(), 2)

    def test_import_a_shared_course_into_a_chosen_resource_group(self):
        # GIVEN
        publisher, course_group, course = self._given_a_publishers_course()
        shared = sharelinkhelper.given_sharing(course)
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        group = coursegrouphelper.given_course_group_exists(user)
        resource_group = resourcegrouphelper.given_resource_group_exists(user, title='My Books')

        # WHEN
        response = sharelinkhelper.post_import_share(self.client, shared.share_token, course_group=group.pk,
                                                     resource_group=resource_group.pk)

        # THEN
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['resource_groups'], 0)
        self.assertEqual(ResourceGroup.objects.filter(user=user).count(), 1)
        self.assertEqual(resource_group.resources.count(), 1)

    def test_import_a_shared_course_without_its_resources(self):
        # GIVEN
        publisher, course_group, course = self._given_a_publishers_course()
        shared = sharelinkhelper.given_sharing(course)
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        group = coursegrouphelper.given_course_group_exists(user)

        # WHEN
        response = sharelinkhelper.post_import_share(self.client, shared.share_token, course_group=group.pk,
                                                     include_resources='false')

        # THEN
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['resources'], 0)
        self.assertEqual(response.data['homework'], 1)
        self.assertFalse(ResourceGroup.objects.filter(user=user).exists())
        self.assertFalse(Resource.objects.filter(resource_group__user=user).exists())
        self.assertFalse(Homework.objects.get(course__course_group=group).resources.exists())

    def test_import_a_shared_course_without_its_resources_dry_run_counts_none(self):
        # GIVEN
        publisher, course_group, course = self._given_a_publishers_course()
        shared = sharelinkhelper.given_sharing(course)
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        group = coursegrouphelper.given_course_group_exists(user)

        # WHEN
        response = sharelinkhelper.post_import_share(self.client, shared.share_token, course_group=group.pk,
                                                     include_resources='false', dry_run='true')

        # THEN
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['resource_groups'], 0)
        self.assertEqual(response.data['resources'], 0)
        self.assertEqual(response.data['homework'], 1)

    def test_import_a_shared_course_rejects_another_users_resource_group(self):
        # GIVEN
        publisher, course_group, course = self._given_a_publishers_course()
        shared = sharelinkhelper.given_sharing(course)
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        group = coursegrouphelper.given_course_group_exists(user)

        # WHEN
        response = sharelinkhelper.post_import_share(self.client, shared.share_token, course_group=group.pk,
                                                     resource_group=ResourceGroup.objects.get(user=publisher).pk)

        # THEN
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(group.courses.exists())

    def test_import_a_shared_course_uses_the_groups_grade_scale_when_its_own_does_not_fit(self):
        # GIVEN
        publisher, course_group, course = self._given_a_publishers_course(grade_scale_template=enums.GRADE_SCALE_4_0)
        shared = sharelinkhelper.given_sharing(course)
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        group = coursegrouphelper.given_course_group_exists(user, grade_scale_template=enums.GRADE_SCALE_10_0)

        # WHEN
        response = sharelinkhelper.post_import_share(self.client, shared.share_token, course_group=group.pk)

        # THEN
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(group.courses.get().grade_scale_template)

    def test_import_a_shared_course_dry_run_saves_nothing(self):
        # GIVEN
        publisher, course_group, course = self._given_a_publishers_course()
        shared = sharelinkhelper.given_sharing(course)
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        group = coursegrouphelper.given_course_group_exists(user)

        # WHEN
        response = sharelinkhelper.post_import_share(self.client, shared.share_token, course_group=group.pk,
                                                     dry_run='true')

        # THEN
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['homework'], 1)
        self.assertNotIn('ids', response.data)
        self.assertFalse(group.courses.exists())

    def test_import_a_share_keeps_clock_times_in_the_recipients_time_zone(self):
        # GIVEN
        publisher, course_group, course = self._given_a_publishers_course()
        shared = sharelinkhelper.given_sharing(course)
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client, time_zone='America/Los_Angeles')
        group = coursegrouphelper.given_course_group_exists(user)

        # WHEN
        sharelinkhelper.post_import_share(self.client, shared.share_token, course_group=group.pk)

        # THEN
        self.assertEqual(Homework.objects.get(course__course_group=group).start,
                         datetime.datetime(2026, 2, 2, 18, tzinfo=datetime.timezone.utc),
                         msg='10:00 in Chicago stays 10:00 in Los Angeles')

    def test_export_shared_downloads_a_file_without_the_email(self):
        # GIVEN
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client, email='student@school.edu')
        course = coursehelper.given_course_exists(coursegrouphelper.given_course_group_exists(user))

        # WHEN
        response = self.client.get(f"{reverse('importexport_export_shared')}?course={course.pk}")

        # THEN
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertRegex(response['Content-Disposition'], r'^attachment; filename=Helium_shared_\d{4}-\d{2}-\d{2}\.json$')
        self.assertNotIn(b'student@school.edu', response.content)
        self.assertEqual(json.loads(response.content)['courses'][0]['title'], course.title)

    def test_export_shared_needs_exactly_one_scope(self):
        # GIVEN
        userhelper.given_a_user_exists_and_is_authenticated(self.client)

        # WHEN
        response = self.client.get(reverse('importexport_export_shared'))

        # THEN
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
