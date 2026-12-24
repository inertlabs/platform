import datetime
import json

from django.test import TestCase

from helium.auth.tests.helpers import userhelper
from helium.common import enums
from helium.feed.models import ExternalCalendar
from helium.importexport.services import sanitizedexportservice
from helium.importexport.services.sanitizedexportservice import SHARE_RULES
from helium.planner.models import Note, Resource
from helium.planner.tests.helpers import categoryhelper, coursegrouphelper, coursehelper, courseschedulehelper, \
    homeworkhelper, resourcegrouphelper, resourcehelper


class TestCaseSanitizedExportService(TestCase):
    def _given_a_shared_group(self, user):
        course_group = coursegrouphelper.given_course_group_exists(user)
        course = coursehelper.given_course_exists(course_group)
        other_course = coursehelper.given_course_exists(course_group, title='Other Course')
        courseschedulehelper.given_course_schedule_exists(course)
        category = categoryhelper.given_category_exists(course, weight=40)
        resource_group = resourcegrouphelper.given_resource_group_exists(user)
        resource = resourcehelper.given_resource_exists(resource_group, courses=[course, other_course])
        homework = homeworkhelper.given_homework_exists(course, category=category, resources=[resource],
                                                        completed=True, current_grade='90/100', priority=90)
        return course_group, course, homework

    def test_every_field_of_a_shared_model_is_classified_once(self):
        for model, rule in SHARE_RULES.items():
            with self.subTest(model=model.__name__):
                # GIVEN
                fields = {field.name for field in model._meta.concrete_fields + model._meta.many_to_many}

                # WHEN
                classified = rule.share + tuple(rule.reset) + rule.replace + rule.never

                # THEN
                self.assertEqual(sorted(classified), sorted(fields),
                                 msg='a new field must be classified as share, reset, replace or never')

    def test_a_shared_group_leaves_out_everything_personal(self):
        # GIVEN
        user = userhelper.given_a_user_exists(email='publisher@school.edu')
        user.settings.enable_private_slug()
        course_group, course, homework = self._given_a_shared_group(user)
        ExternalCalendar.objects.create(title='Mine', url='http://calendar.example.com/private.ics', user=user)
        Note.objects.create(title='Private note', content={'ops': [{'insert': 'secret thoughts\n'}]}, user=user)

        # WHEN
        data = sanitizedexportservice.sanitize_for_share(course_group)

        # THEN
        serialized = json.dumps(data)
        for private in ('publisher@school.edu', user.settings.private_slug, 'calendar.example.com', 'secret thoughts',
                        '90/100'):
            self.assertNotIn(private, serialized)
        self.assertEqual((data['homework'][0]['completed'], data['homework'][0]['priority'],
                          data['homework'][0]['current_grade']), (False, 50, enums.UNGRADED))
        self.assertEqual((data['resources'][0]['status'], data['resources'][0]['condition']),
                         (Resource._meta.get_field('status').default, Resource._meta.get_field('condition').default))
        self.assertNotIn('shown_on_calendar', data['course_groups'][0])
        self.assertEqual(set(data), {'time_zone', 'course_groups', 'courses', 'course_schedules', 'categories',
                                     'resource_groups', 'resources', 'homework'})

    def test_shared_homework_keeps_its_points_possible_without_its_score(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        course = coursehelper.given_course_exists(coursegrouphelper.given_course_group_exists(user))
        homeworkhelper.given_homework_exists(course, completed=True, current_grade='17/20')
        homeworkhelper.given_homework_exists(course, current_grade='-1/150')

        # WHEN
        data = sanitizedexportservice.sanitize_for_share(course)

        # THEN
        self.assertEqual([homework['current_grade'] for homework in data['homework']], ['-1/20', '-1/150'])

    def test_a_shared_group_numbers_ids_from_one_and_keeps_references(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        course_group, course, homework = self._given_a_shared_group(user)

        # WHEN
        data = sanitizedexportservice.sanitize_for_share(course_group)

        # THEN
        for section in ('course_groups', 'courses', 'course_schedules', 'categories', 'resource_groups', 'resources',
                        'homework'):
            self.assertEqual([row['id'] for row in data[section]], list(range(1, len(data[section]) + 1)),
                             msg=f'{section} ids are numbered from 1, never primary keys')
        shared_course = next(row for row in data['courses'] if row['title'] == course.title)
        shared_homework = data['homework'][0]
        self.assertEqual(shared_homework['course'], shared_course['id'])
        self.assertEqual(data['categories'][shared_homework['category'] - 1]['weight'], '40.00')
        self.assertEqual(data['resources'][0]['courses'], [row['id'] for row in data['courses']])

    def test_a_shared_course_leaves_out_its_group_and_other_courses(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        course_group, course, homework = self._given_a_shared_group(user)

        # WHEN
        data = sanitizedexportservice.sanitize_for_share(course)

        # THEN
        self.assertEqual(data['course_groups'], [])
        self.assertEqual(len(data['courses']), 1)
        self.assertNotIn('course_group', data['courses'][0])
        self.assertEqual(data['resources'][0]['courses'], [1])

    def test_a_shared_course_includes_resources_linked_only_through_its_homework(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        course_group = coursegrouphelper.given_course_group_exists(user)
        course = coursehelper.given_course_exists(course_group)
        resource = resourcehelper.given_resource_exists(resourcegrouphelper.given_resource_group_exists(user))
        homeworkhelper.given_homework_exists(course, resources=[resource])

        # WHEN
        data = sanitizedexportservice.sanitize_for_share(course)

        # THEN
        self.assertEqual([row['title'] for row in data['resources']], [resource.title])
        self.assertEqual(data['resources'][0]['courses'], [])
        self.assertEqual(data['homework'][0]['resources'], [1])

    def test_a_shared_schedule_carries_the_publishers_time_zone(self):
        # GIVEN
        user = userhelper.given_a_user_exists(time_zone='Asia/Tokyo')
        course_group = coursegrouphelper.given_course_group_exists(user, start_date=datetime.date(2026, 1, 5))

        # WHEN
        data = sanitizedexportservice.sanitize_for_share(course_group)

        # THEN
        self.assertEqual(data['time_zone'], 'Asia/Tokyo')
