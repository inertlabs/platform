from django.conf import settings
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from helium.common import enums


class TestCaseInfoViews(APITestCase):
    def test_info(self):
        # WHEN
        response = self.client.get(reverse('resource_info'))

        # THEN
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(settings.PROJECT_NAME, response.data['name'])
        self.assertEqual(settings.PROJECT_TAGLINE, response.data['tagline'])
        self.assertEqual(settings.PROJECT_VERSION, response.data['version'])
        self.assertEqual(settings.MINIMUM_SUPPORTED_VERSION, response.data['minimum_supported_version'])
        self.assertEqual(settings.MAX_UPLOAD_SIZE, response.data['max_upload_size'])
        self.assertEqual(settings.ACCESS_TOKEN_TTL_MINUTES, response.data['access_token_lifetime_minutes'])
        self.assertEqual(settings.REFRESH_TOKEN_TTL_DAYS, response.data['refresh_token_lifetime_days'])
        self.assertEqual(['google', 'apple', 'microsoft'], response.data['oauth_providers'])
        self.assertEqual(['json', 'ics', 'zip'], response.data['import_file_types'])
        self.assertEqual([enums.EMAIL, enums.PUSH], response.data['reminder_types'])

    @override_settings(OAUTH_PROVIDERS=['google', 'microsoft'])
    def test_info_lists_only_enabled_oauth_providers(self):
        # WHEN
        response = self.client.get(reverse('resource_info'))

        # THEN
        self.assertEqual(['google', 'microsoft'], response.data['oauth_providers'])

    @override_settings(OAUTH_PROVIDERS=[])
    def test_info_lists_no_oauth_providers_when_none_enabled(self):
        # WHEN
        response = self.client.get(reverse('resource_info'))

        # THEN
        self.assertEqual([], response.data['oauth_providers'])

    @override_settings(DISABLE_PUSH=True)
    def test_info_omits_push_reminders_when_push_disabled(self):
        # WHEN
        response = self.client.get(reverse('resource_info'))

        # THEN
        self.assertEqual([enums.EMAIL], response.data['reminder_types'])
