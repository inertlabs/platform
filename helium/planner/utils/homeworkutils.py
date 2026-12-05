from helium.planner.services import recurrenceservice


def num_homework(context, obj, owner) -> int:
    """
    The annotated homework count of `obj`, counting a repeating homework once per occurrence.

    :param context: The serializer's context, with the `request`.
    :param obj: A course group, course or category, annotated with `annotated_num_homework`.
    :param owner: `course_group`, `course` or `category`, naming what `obj` is.
    :return: The count, or 0 when `obj` isn't annotated, as a newly created one has no homework.
    """
    if not hasattr(obj, 'annotated_num_homework'):
        return 0
    if 'extra_series_occurrences' not in context:
        context['extra_series_occurrences'] = recurrenceservice.get_extra_series_occurrences(context['request'].user.pk)
    return obj.annotated_num_homework + context['extra_series_occurrences'][owner][obj.pk]
