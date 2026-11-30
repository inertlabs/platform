from django.apps import apps
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, override_settings


class TestCaseApps(SimpleTestCase):
    @override_settings(CONFIGURED_OAUTH_PROVIDERS=['google', 'facebook'])
    def test_unknown_provider_fails_startup(self):
        # WHEN
        with self.assertRaises(ImproperlyConfigured) as context:
            apps.get_app_config('helium_auth').ready()

        # THEN
        self.assertIn('facebook', str(context.exception))

    @override_settings(CONFIGURED_OAUTH_PROVIDERS=['gogle'], OAUTH_PROVIDERS=[])
    def test_unknown_provider_fails_startup_without_firebase(self):
        # WHEN
        with self.assertRaises(ImproperlyConfigured) as context:
            apps.get_app_config('helium_auth').ready()

        # THEN
        self.assertIn('gogle', str(context.exception))
