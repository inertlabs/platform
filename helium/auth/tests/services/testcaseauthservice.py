from django.test import SimpleTestCase, override_settings

from helium.auth.services.authservice import enabled_oauth_providers


class TestCaseAuthService(SimpleTestCase):
    @override_settings(OAUTH_PROVIDERS=None)
    def test_all_providers_enabled_when_unset(self):
        # THEN
        self.assertEqual(enabled_oauth_providers(), ['google', 'apple', 'microsoft'])

    @override_settings(OAUTH_PROVIDERS=['microsoft', 'google'])
    def test_subset_enabled_in_provider_order(self):
        # THEN
        self.assertEqual(enabled_oauth_providers(), ['google', 'microsoft'])

    @override_settings(OAUTH_PROVIDERS=[])
    def test_no_providers_enabled_when_empty(self):
        # THEN
        self.assertEqual(enabled_oauth_providers(), [])
