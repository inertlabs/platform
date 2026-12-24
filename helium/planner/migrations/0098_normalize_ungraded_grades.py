from django.db import migrations

from helium.common import enums
from helium.common.utils import gradeutils
from helium.planner.services import gradingservice


def normalize_ungraded_grades(apps, schema_editor):
    """
    Store every ungraded homework as the one ungraded marker, then recompute the grades of the categories, classes and groups
    that held another form of it, which had counted as a graded negative score.
    """
    Homework = apps.get_model('planner', 'Homework')
    Course = apps.get_model('planner', 'Course')

    category_ids = set()
    course_ids = set()
    for homework in Homework.objects.filter(current_grade__startswith='-').exclude(current_grade=enums.UNGRADED):
        if gradeutils.normalize_ungraded(homework.current_grade).startswith(enums.UNGRADED_PREFIX):
            Homework.objects.filter(pk=homework.pk).update(current_grade=enums.UNGRADED)
            category_ids.add(homework.category_id)
            course_ids.add(homework.course_id)

    for category_id in category_ids:
        gradingservice.recalculate_category_grade(category_id)

    for course_id in course_ids:
        gradingservice.recalculate_course_grade(course_id)

    course_group_ids = set(Course.objects.filter(pk__in=course_ids).values_list('course_group_id', flat=True))
    for course_group_id in course_group_ids:
        gradingservice.recalculate_course_group_grade(course_group_id)


class Migration(migrations.Migration):

    dependencies = [
        ('planner', '0097_deprecate_resource_statuses'),
    ]

    operations = [
        migrations.RunPython(normalize_ungraded_grades, migrations.RunPython.noop),
    ]
