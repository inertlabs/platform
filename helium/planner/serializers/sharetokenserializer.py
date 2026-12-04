import logging

from rest_framework import serializers

logger = logging.getLogger(__name__)


class ShareTokenSerializer(serializers.Serializer):
    share_token = serializers.CharField(help_text='The new token in its share link.')
