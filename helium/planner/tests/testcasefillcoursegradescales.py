import importlib

from django.apps import apps
from django.test import TestCase

from helium.auth.tests.helpers import userhelper
from helium.common import enums
from helium.common.utils import gradeutils
from helium.planner.models import Course
from helium.planner.tests.helpers import coursegrouphelper, coursehelper

migration = importlib.import_module('helium.planner.migrations.0095_course_grade_scale')


class TestCaseFillCourseGradeScales(TestCase):
    def test_a_class_on_a_preset_gets_that_presets_bands_and_keeps_its_grade_point(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        course_group = coursegrouphelper.given_course_group_exists(
            user, grade_scale_template=enums.GRADE_SCALE_4_0_PLUS_MINUS)
        course = coursehelper.given_graded_course_exists(course_group, 91, credits=3,
                                                         grade_scale_template=enums.GRADE_SCALE_4_0)
        grade_point = Course.objects.get(pk=course.pk).grade_point
        Course.objects.filter(pk=course.pk).update(grade_scale=None)

        # WHEN
        migration.fill_course_grade_scales(apps, None)

        # THEN
        course.refresh_from_db()
        self.assertEqual(course.grade_scale, gradeutils.preset_grade_scale(enums.GRADE_SCALE_4_0))
        self.assertEqual(course.grade_scale_template, enums.GRADE_SCALE_4_0)
        self.assertEqual(course.grade_point, grade_point)

    def test_a_class_on_its_groups_scale_keeps_using_it(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        course_group = coursegrouphelper.given_course_group_exists(user)
        course = coursehelper.given_course_exists(course_group)

        # WHEN
        migration.fill_course_grade_scales(apps, None)

        # THEN
        course.refresh_from_db()
        self.assertIsNone(course.grade_scale)
        self.assertIsNone(course.grade_scale_template)

    def test_a_class_on_the_removed_4_5_preset_keeps_its_rules_as_a_custom_scale(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        course_group = coursegrouphelper.given_course_group_exists(user, grade_scale=migration._GRADE_SCALE_4_5_BANDS)
        course = coursehelper.given_graded_course_exists(course_group, 96, credits=3)
        grade_point = Course.objects.get(pk=course.pk).grade_point
        Course.objects.filter(pk=course.pk).update(grade_scale=None, grade_scale_template=4)

        # WHEN
        migration.fill_course_grade_scales(apps, None)

        # THEN
        course.refresh_from_db()
        self.assertEqual(course.grade_scale, migration._GRADE_SCALE_4_5_BANDS)
        self.assertIsNone(course.grade_scale_template)
        self.assertEqual(course.grade_point, grade_point)
        self.assertEqual(float(grade_point), 4.5)
