import json

from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from helium.auth.tests.helpers import userhelper
from helium.planner.models import Category
from helium.planner.tests.helpers import categoryhelper, coursegrouphelper, coursehelper, homeworkhelper


class TestCaseGradingWeightedSwitch(APITestCase):
    def setUp(self):
        self.user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        self.course_group = coursegrouphelper.given_course_group_exists(self.user)
        self.course = coursehelper.given_course_exists(self.course_group)
        self.uncategorized = categoryhelper.given_category_exists(self.course, title='Uncategorized', weight=0)
        homeworkhelper.given_homework_exists(self.course, category=self.uncategorized, completed=True,
                                             current_grade='45/50')
        homeworkhelper.given_homework_exists(self.course, category=self.uncategorized, completed=True,
                                             current_grade='30/50')

    def test_adding_weighted_category_without_graded_work_leaves_class_ungraded(self):
        # GIVEN
        self.course.refresh_from_db()
        self.assertEqual(float(self.course.current_grade), 75)

        # WHEN
        response = self._create_category('Exams', 40)

        # THEN
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.course.refresh_from_db()
        self.assertEqual(float(self.course.current_grade), -1,
                         'a weighted class with no graded work in a weighted category has no grade')
        self.assertEqual(float(self.course.grade_point), -1, 'an ungraded class has no grade point')

    def test_switching_between_weighted_and_points_based_recalculates_grade(self):
        # GIVEN
        exams_pk = self._create_category('Exams', 40).data['id']
        exams = Category.objects.get(pk=exams_pk)

        # WHEN
        homeworkhelper.given_homework_exists(self.course, category=exams, completed=True, current_grade='80/100')

        # THEN
        self.course.refresh_from_db()
        self.assertEqual(float(self.course.current_grade), 80,
                         'weighted: only Exams counts; Uncategorized (weight 0) is ignored')

        # WHEN
        response = self.client.put(
            reverse('planner_coursegroups_courses_categories_detail',
                    kwargs={'course_group': self.course_group.pk, 'course': self.course.pk, 'pk': exams_pk}),
            json.dumps({'title': 'Exams', 'weight': 0, 'color': '#7bd148'}),
            content_type='application/json')

        # THEN
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.course.refresh_from_db()
        self.assertEqual(float(self.course.current_grade), 77.5,
                         'points-based again: (45 + 30 + 80) / (50 + 50 + 100)')

    def _create_category(self, title, weight):
        return self.client.post(
            reverse('planner_coursegroups_courses_categories_list',
                    kwargs={'course_group': self.course_group.pk, 'course': self.course.pk}),
            json.dumps({'title': title, 'weight': weight, 'color': '#7bd148'}),
            content_type='application/json')
