from django.test import TestCase

from helium.auth.tests.helpers import userhelper
from helium.planner.tests.helpers import categoryhelper, coursegrouphelper, coursehelper, homeworkhelper


class TestCaseGradingTermGrade(TestCase):
    def test_term_grade_is_plain_average_of_graded_classes(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        course_group = coursegrouphelper.given_course_group_exists(user)
        course_a = coursehelper.given_course_exists(course_group, credits=3)
        category_a = categoryhelper.given_category_exists(course_a)
        course_b = coursehelper.given_course_exists(course_group, credits=1)
        category_b = categoryhelper.given_category_exists(course_b)
        course_c = coursehelper.given_course_exists(course_group, credits=3)
        category_c = categoryhelper.given_category_exists(course_c)

        # WHEN
        homeworkhelper.given_homework_exists(course_a, category=category_a, completed=True, current_grade='80/100')
        homeworkhelper.given_homework_exists(course_a, category=category_a, completed=True, current_grade='100/100')
        homeworkhelper.given_homework_exists(course_b, category=category_b, completed=True, current_grade='70/100')
        homeworkhelper.given_homework_exists(course_c, category=category_c, completed=True, current_grade='-1/100')
        homeworkhelper.given_homework_exists(course_c, category=category_c, completed=False, current_grade='20/100')

        # THEN
        course_group.refresh_from_db()
        course_a.refresh_from_db()
        course_b.refresh_from_db()
        course_c.refresh_from_db()
        self.assertEqual(float(course_a.current_grade), 90)
        self.assertEqual(float(course_b.current_grade), 70)
        self.assertEqual(course_c.current_grade, -1)
        self.assertEqual(float(course_group.overall_grade), 80,
                         'term grade is the uncredited average of graded classes, ignoring the ungraded one')

    def test_term_with_only_ungraded_class_has_no_grade(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        course_group = coursegrouphelper.given_course_group_exists(user)
        course = coursehelper.given_course_exists(course_group, credits=3)
        category = categoryhelper.given_category_exists(course)

        # WHEN
        homeworkhelper.given_homework_exists(course, category=category, completed=True, current_grade='-1/100')
        homeworkhelper.given_homework_exists(course, category=category, completed=False, current_grade='95/100')

        # THEN
        course_group.refresh_from_db()
        self.assertEqual(course_group.overall_grade, -1)
