import logging

from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from helium.auth.services.authservice import enabled_oauth_providers
from helium.common.serializers.infoserializer import InfoSerializer
from helium.common.views.base import HeliumAPIView
from helium.planner.services.reminderservice import available_reminder_types

logger = logging.getLogger(__name__)


class InfoResourceView(GenericViewSet, HeliumAPIView):
    serializer_class = InfoSerializer

    @extend_schema(summary='Retrieve API runtime info and limits')
    def info(self, request, *args, **kwargs):
        """
        Return runtime configuration: version, upload limits, token lifetimes, accepted file types, supported OAuth
        providers, deliverable reminder types.
        """
        serializer = InfoSerializer({
            'name': settings.PROJECT_NAME,
            'tagline': settings.PROJECT_TAGLINE,
            'version': settings.PROJECT_VERSION,
            'minimum_supported_version': settings.MINIMUM_SUPPORTED_VERSION,
            'max_upload_size': settings.MAX_UPLOAD_SIZE,
            'access_token_lifetime_minutes': settings.ACCESS_TOKEN_TTL_MINUTES,
            'refresh_token_lifetime_days': settings.REFRESH_TOKEN_TTL_DAYS,
            'oauth_providers': enabled_oauth_providers(),
            'reminder_types': available_reminder_types(),
            'import_file_types': settings.FILE_TYPES,
        })

        return Response(serializer.data)
