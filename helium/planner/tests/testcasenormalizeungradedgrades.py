import importlib

from django.apps import apps
from django.test import TestCase

from helium.auth.tests.helpers import userhelper
from helium.common import enums
from helium.planner.models import Category, Course, CourseGroup, Homework
from helium.planner.tests.helpers import coursehelper, homeworkhelper

migration = importlib.import_module('helium.planner.migrations.0098_normalize_ungraded_grades')


class TestCaseNormalizeUngradedGrades(TestCase):
    def test_stores_other_ungraded_forms_as_the_marker_and_recalculates_category_class_and_term(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        course_group, course, category = coursehelper.given_course_with_category_exists(user)
        homeworkhelper.given_homework_exists(course, category=category, completed=True, current_grade='90/100')
        ungraded = homeworkhelper.given_homework_exists(course, category=category, completed=True,
                                                        current_grade='-1/50')

        # WHEN
        migration.normalize_ungraded_grades(apps, None)

        # THEN
        self.assertEqual(Homework.objects.get(pk=ungraded.pk).current_grade, enums.UNGRADED)
        self.assertAlmostEqual(float(Category.objects.get(pk=category.pk).average_grade), 90, places=4)
        self.assertAlmostEqual(float(Course.objects.get(pk=course.pk).current_grade), 90, places=4)
        self.assertAlmostEqual(float(CourseGroup.objects.get(pk=course_group.pk).overall_grade), 90, places=4)

    def test_leaves_graded_and_canonical_ungraded_homework_alone(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        course_group, course, category = coursehelper.given_course_with_category_exists(user)
        graded = homeworkhelper.given_homework_exists(course, category=category, completed=True,
                                                      current_grade='45/50')
        ungraded = homeworkhelper.given_homework_exists(course, category=category, current_grade=enums.UNGRADED)

        # WHEN
        migration.normalize_ungraded_grades(apps, None)

        # THEN
        self.assertEqual(Homework.objects.get(pk=graded.pk).current_grade, '45/50')
        self.assertEqual(Homework.objects.get(pk=ungraded.pk).current_grade, enums.UNGRADED)
