import datetime
from zoneinfo import ZoneInfo

from dateutil import parser

from helium.planner.models import Homework


def given_homework_exists(course, title='💻 Test Homework', all_day=False, show_end_time=True,
                          start=datetime.datetime(2017, 5, 8, 16, 0, 0, tzinfo=datetime.timezone.utc),
                          end=datetime.datetime(2017, 5, 8, 18, 0, 0, tzinfo=datetime.timezone.utc),
                          priority=65, current_grade='-1/100',
                          completed=False, category=None, resources=None, recurrence_rule=None,
                          exception_dates=None):
    if resources is None:
        resources = []

    homework = Homework.objects.create(title=title,
                                       all_day=all_day,
                                       show_end_time=show_end_time,
                                       start=start,
                                       end=end,
                                       priority=priority,
                                       current_grade=current_grade,
                                       completed=completed,
                                       category=category,
                                       course=course,
                                       recurrence_rule=recurrence_rule,
                                       exception_dates=exception_dates)

    for resource in resources:
        homework.resources.add(resource)

    return homework


def given_graded_homework_exists(course, category, grade, start):
    return given_homework_exists(course, category=category, completed=True, current_grade=f'{grade}/100',
                                 start=start, end=start + datetime.timedelta(hours=1))


def given_weekly_homework_exists(course, start=None, duration=datetime.timedelta(hours=1),
                                 recurrence_rule='FREQ=WEEKLY;BYDAY=MO', **kwargs):
    start = start or datetime.datetime(2030, 4, 1, 9, 0,
                                       tzinfo=ZoneInfo(course.course_group.user.settings.time_zone))
    return given_homework_exists(course, start=start, end=start + duration, recurrence_rule=recurrence_rule,
                                 **kwargs)


def verify_homework_matches_data(test_case, homework, data):
    test_case.assertEqual(homework.title, data['title'])
    test_case.assertEqual(homework.all_day, data['all_day'])
    test_case.assertEqual(homework.show_end_time, data['show_end_time'])
    test_case.assertEqual(homework.start, parser.parse(data['start']))
    test_case.assertEqual(homework.end, parser.parse(data['end']))
    test_case.assertEqual(homework.priority, data['priority'])
    test_case.assertEqual(homework.current_grade, data['current_grade'])
    test_case.assertEqual(homework.completed, data['completed'])
    if 'calendar_item_type' in data:
        test_case.assertEqual(homework.calendar_item_type, data['calendar_item_type'])
    if 'category' in data:
        test_case.assertEqual(homework.category.pk, int(data['category']))
    for resource_id in data.get('resources', data.get('resources', [])):
        test_case.assertTrue(homework.resources.filter(pk=resource_id).exists())
    test_case.assertEqual(homework.course.pk, int(data['course']))


def given_homework_due_at(course, title, start, **kwargs):
    length = datetime.timedelta(days=1) if kwargs.get('all_day') else datetime.timedelta(hours=1)
    return given_homework_exists(course, title=title, start=start, end=start + length, **kwargs)


def given_single_and_repeating_homework_exist(course, category=None):
    first = datetime.datetime(2026, 1, 5, 16, 0, 0, tzinfo=datetime.timezone.utc)
    given_homework_exists(course, category=category, start=first, end=first + datetime.timedelta(hours=1))
    given_homework_exists(course, category=category, start=first, end=first + datetime.timedelta(hours=1),
                          recurrence_rule='FREQ=WEEKLY;COUNT=4')
    given_homework_exists(course, category=category, start=first, end=first + datetime.timedelta(hours=1),
                          recurrence_rule='FREQ=WEEKLY;COUNT=3', exception_dates=['2026-01-12T16:00:00Z'])
