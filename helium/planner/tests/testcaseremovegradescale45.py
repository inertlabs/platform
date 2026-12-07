import importlib

from django.apps import apps
from django.test import TestCase

from helium.auth.tests.helpers import userhelper
from helium.planner.models import CourseGroup
from helium.planner.tests.helpers import coursegrouphelper, coursehelper

migration = importlib.import_module('helium.planner.migrations.0094_remove_grade_scale_4_5')
grade_scale_4_5 = importlib.import_module('helium.planner.migrations.0095_course_grade_scale')._GRADE_SCALE_4_5_BANDS


class TestCaseRemoveGradeScale45(TestCase):
    def test_a_group_on_the_4_5_preset_keeps_its_bands_as_a_custom_scale(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        course_group = coursegrouphelper.given_course_group_exists(user, grade_scale=grade_scale_4_5)
        coursehelper.given_graded_course_exists(course_group, 96, credits=3)
        CourseGroup.objects.filter(pk=course_group.pk).update(grade_scale_template=4)
        gpa = CourseGroup.objects.get(pk=course_group.pk).gpa

        # WHEN
        migration.make_grade_scale_4_5_groups_custom(apps, None)

        # THEN
        course_group.refresh_from_db()
        self.assertIsNone(course_group.grade_scale_template)
        self.assertEqual(course_group.grade_scale, grade_scale_4_5)
        self.assertEqual(course_group.gpa, gpa)
        self.assertEqual(float(gpa), 4.5)

    def test_a_group_on_another_preset_keeps_it(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        course_group = coursegrouphelper.given_course_group_exists(user)
        template = course_group.grade_scale_template

        # WHEN
        migration.make_grade_scale_4_5_groups_custom(apps, None)

        # THEN
        course_group.refresh_from_db()
        self.assertEqual(course_group.grade_scale_template, template)
