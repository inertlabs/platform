import logging
from typing import Union

from django.db import transaction
from rest_framework.exceptions import NotFound

from helium.common.utils import metricutils
from helium.importexport.services import importservice, sanitizedexportservice
from helium.planner.models import Course, CourseGroup

logger = logging.getLogger(__name__)


def get_shared_scope(share_token) -> Union[CourseGroup, Course]:
    """
    :param share_token: The token from a share link.
    :return: The course group or course the link shares, when its sharing is on.
    :raises NotFound: The same for a token that never existed, was rotated, or has sharing off.
    """
    scope = (CourseGroup.objects.filter(share_token=share_token, share_enabled=True)
             .select_related('user__settings').first()
             or Course.objects.filter(share_token=share_token, share_enabled=True)
             .select_related('course_group__user__settings').first())
    if scope is None:
        raise NotFound()

    return scope


@transaction.atomic
def import_shared_schedule(request, share_token, dry_run=False, course_group_id=None, resource_group_id=None,
                           include_resources=True):
    """
    Copy what a share link shares, as it is now, into the requesting user's account. Each copied course remembers
    the course it was copied from.

    :param request: The request performing the import.
    :param share_token: The token from the share link.
    :param dry_run: Validate the import, then roll it back.
    :param course_group_id: The user's course group to add a shared course to. Ignored when the link shares a course
                            group, which is always imported as a new one.
    :param resource_group_id: The user's resource group to add the shared resources to, or None to import the
                              shared resource groups as new ones.
    :param include_resources: False to import no resources or resource groups, and homework without its resources.
    :return: What `importservice.import_user` returns.
    :raises NotFound: When the link can't be opened (see `get_shared_scope`).
    """
    scope = get_shared_scope(share_token)
    data = sanitizedexportservice.sanitize_for_share(scope)
    if not include_resources:
        data = {**data, 'resource_groups': [], 'resources': [],
                'homework': [{**homework, 'resources': []} for homework in data['homework']]}

    counts, imported = importservice.import_user(
        request, data, dry_run=dry_run,
        course_group_id=course_group_id if isinstance(scope, Course) else None,
        resource_group_id=resource_group_id)

    if not dry_run:
        transaction.on_commit(lambda: metricutils.increment('user.export.sanitized', request=request,
                                                                extra_tags=['delivery:link']))
        transaction.on_commit(lambda: metricutils.increment('user.import.share', request=request))

    logger.info(f"Shared {type(scope).__name__} {scope.pk} imported for user {request.user.pk} (dry_run={dry_run})")

    return counts, imported
