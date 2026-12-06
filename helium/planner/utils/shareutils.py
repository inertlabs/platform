from collections import Counter, defaultdict

from django.db.models import Q, QuerySet

from helium.planner.models import Course, Homework, Resource


def shared_resources(courses) -> QuerySet:
    """
    :param courses: The courses a share carries.
    :return: The resources the share carries: each linked to one of the courses, or to one of their homework.
    """
    return Resource.objects.filter(Q(courses__in=courses) | Q(homework__course__in=courses)).distinct()


def count_shared_resources(user_id) -> dict:
    """
    Count, for each of the user's course groups and courses, the resources a share of it carries, by the rule
    :func:`shared_resources` applies.

    :param user_id: The user's id.
    :return: `Counter`s keyed `course_group` and `course`, each by id.
    """
    links = set(Resource.courses.through.objects.filter(course__course_group__user_id=user_id)
                .values_list('course_id', 'resource_id'))
    links |= set(Homework.resources.through.objects.filter(homework__course__course_group__user_id=user_id)
                 .values_list('homework__course_id', 'resource_id'))
    course_groups = dict(Course.objects.for_user(user_id).values_list('pk', 'course_group_id'))

    resources = {'course_group': defaultdict(set), 'course': defaultdict(set)}
    for course_id, resource_id in links:
        resources['course'][course_id].add(resource_id)
        resources['course_group'][course_groups[course_id]].add(resource_id)
    return {owner: Counter({pk: len(ids) for pk, ids in by_owner.items()}) for owner, by_owner in resources.items()}


def num_resources(context, obj, owner) -> int:
    """
    The number of resources a share of `obj` carries.

    :param context: The serializer's context, with the `request`.
    :param obj: A course group or course.
    :param owner: `course_group` or `course`, naming what `obj` is.
    :return: The count.
    """
    if 'shared_resource_counts' not in context:
        context['shared_resource_counts'] = count_shared_resources(context['request'].user.pk)
    return context['shared_resource_counts'][owner][obj.pk]
