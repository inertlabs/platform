import logging

from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema, OpenApiParameter
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from helium.common import errorcodes
from helium.common.views.base import HeliumAPIView, int_query_param, is_dry_run
from helium.importexport.serializers.importerializer import ImportSerializer
from helium.importexport.serializers.sharelinkserializer import SharedScheduleSerializer
from helium.importexport.services import sanitizedexportservice, sharelinkservice
from helium.planner.models import Course, CourseGroup

logger = logging.getLogger(__name__)


class SharedScheduleView(GenericViewSet, HeliumAPIView):
    serializer_class = SharedScheduleSerializer
    permission_classes = (IsAuthenticated,)

    @extend_schema(summary='Preview a shared schedule')
    def preview(self, request, share_token, *args, **kwargs):
        """
        Return what importing the share link with this `share_token` would add, as it is now. A link that doesn't
        exist, was rotated, or has sharing off returns `404`.
        """
        scope = sharelinkservice.get_shared_scope(share_token)

        serializer = SharedScheduleSerializer({
            'scope': 'course_group' if isinstance(scope, CourseGroup) else 'course',
            'schedule': sanitizedexportservice.sanitize_for_share(scope),
        })

        return Response(serializer.data)

    @extend_schema(
        summary='Import a shared schedule',
        request=None,
        responses={200: ImportSerializer},
        parameters=[
            OpenApiParameter(
                name='dry_run',
                type=bool,
                description='`true` validates the import and returns the counts it would import, without saving '
                            'anything.',
            ),
            OpenApiParameter(
                name='course_group',
                type=int,
                description='The course group to add the shared course to. Required when the link shares a course; '
                            'ignored when it shares a course group, which is always imported as a new one.',
            ),
            OpenApiParameter(
                name='resource_group',
                type=int,
                description='A resource group to add the shared resources to. Without it, the shared resource groups '
                            'are imported as new ones.',
            ),
            OpenApiParameter(
                name='include_resources',
                type=bool,
                default=True,
                description='`false` imports no resources or resource groups, and homework without its resources.',
            ),
        ],
    )
    def import_shared(self, request, share_token, *args, **kwargs):
        """
        Copy what the share link with this `share_token` shares, as it is now, into the authenticated user's account.
        The copy is the user's own and doesn't follow later changes. A shared course whose `grade_scale_template`
        doesn't fit the `course_group`'s `grade_scale` uses the group's `grade_scale` instead. A link that doesn't
        exist, was rotated, or has sharing off returns `404`, and the user's own link returns `400`.
        """
        dry_run = is_dry_run(request)
        course_group_id = int_query_param(request, 'course_group')
        resource_group_id = int_query_param(request, 'resource_group')
        include_resources = request.query_params.get('include_resources') != 'false'

        scope = sharelinkservice.get_shared_scope(share_token)
        if scope.get_user() == request.user:
            raise ValidationError(gettext("You can't add your own share link to your Helium."),
                                  code=errorcodes.SHARE_OWN)
        if isinstance(scope, Course) and course_group_id is None:
            raise ValidationError({'course_group': serializers.Field.default_error_messages['required']},
                                  code=errorcodes.REQUIRED)

        counts, imported = sharelinkservice.import_shared_schedule(request, share_token, dry_run=dry_run,
                                                                   course_group_id=course_group_id,
                                                                   resource_group_id=resource_group_id,
                                                                   include_resources=include_resources)

        serializer = ImportSerializer({
            **dict(zip(('external_calendars', 'course_groups', 'courses', 'course_schedules', 'categories',
                        'resource_groups', 'resources', 'events', 'homework', 'reminders', 'notes'), counts)),
            **({} if dry_run else {'ids': imported.ids()}),
        })

        return Response(serializer.data)
