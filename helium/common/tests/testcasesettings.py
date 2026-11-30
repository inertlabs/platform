from django.test import SimpleTestCase

from helium.common.tests.helpers.confighelper import FIREBASE_ENV, given_config_loaded


class TestCaseSettings(SimpleTestCase):
    def test_hosts_default_to_helium_domains(self):
        # WHEN
        common = given_config_loaded('common')

        # THEN
        self.assertEqual(common.PROJECT_API_HOST, 'https://api.heliumedu.com')
        self.assertEqual(common.PROJECT_APP_HOST, 'https://app.heliumedu.com')
        self.assertEqual(common.ALLOWED_HOSTS, ['api.heliumedu.com'])

    def test_hosts_from_environment(self):
        # WHEN
        common = given_config_loaded('common', {
            'PROJECT_API_HOST': 'https://helium-api.mycollege.edu',
            'PROJECT_FLUTTER_APP_HOST': 'https://helium.mycollege.edu',
            'PROJECT_LANDING_HOST': 'https://www.mycollege.edu',
        })

        # THEN
        self.assertEqual(common.ALLOWED_HOSTS, ['helium-api.mycollege.edu'])
        self.assertIn('https://helium.mycollege.edu', common.CORS_ALLOWED_ORIGINS)
        self.assertIn('https://helium.mycollege.edu', common.CSRF_TRUSTED_ORIGINS)
        self.assertIn('https://mycollege.edu', common.CORS_ALLOWED_ORIGINS)
        self.assertNotIn('https://app.heliumedu.com', common.CORS_ALLOWED_ORIGINS)

    def test_email_domain_defaults_to_helium(self):
        # WHEN
        common = given_config_loaded('common')

        # THEN
        self.assertEqual(common.EMAIL_ADDRESS, 'contact@heliumedu.com')
        self.assertEqual(common.ADMIN_EMAIL_ADDRESS, 'support@heliumedu.com')
        self.assertEqual(common.DEFAULT_FROM_EMAIL, 'Helium <contact@heliumedu.com>')

    def test_email_domain_from_environment(self):
        # WHEN
        common = given_config_loaded('common', {'PLATFORM_EMAIL_DOMAIN': 'mycollege.edu'})

        # THEN
        self.assertEqual(common.EMAIL_ADDRESS, 'contact@mycollege.edu')
        self.assertEqual(common.ADMIN_EMAIL_ADDRESS, 'support@mycollege.edu')
        self.assertEqual(common.SERVER_EMAIL, 'support@mycollege.edu')
        self.assertEqual(common.DEFAULT_FROM_EMAIL, 'Helium <contact@mycollege.edu>')

    def test_admin_allowed_domains_from_environment(self):
        # WHEN
        common = given_config_loaded('common', {'ADMIN_ALLOWED_DOMAINS': 'mycollege.edu, it.mycollege.edu'})

        # THEN
        self.assertEqual(common.ADMIN_ALLOWED_DOMAINS, ['mycollege.edu', 'it.mycollege.edu'])

    def test_bucket_names_default_to_helium_prefix(self):
        # WHEN
        deploy = given_config_loaded('deploy')

        # THEN
        self.assertEqual(deploy.AWS_STORAGE_BUCKET_NAME, 'heliumedu.prod.platform.static')
        self.assertEqual(deploy.AWS_MEDIA_STORAGE_BUCKET_NAME, 'heliumedu.prod.media')
        self.assertEqual(deploy.STORAGES['default']['BACKEND'], 'conf.storages.S3MediaStorage')

    def test_bucket_names_from_environment_prefix(self):
        # WHEN
        deploy = given_config_loaded('deploy', {'PLATFORM_AWS_S3_BUCKET_PREFIX': 'mycollege'})

        # THEN
        self.assertEqual(deploy.AWS_STORAGE_BUCKET_NAME, 'mycollege.prod.platform.static')
        self.assertEqual(deploy.AWS_MEDIA_STORAGE_BUCKET_NAME, 'mycollege.prod.media')
        self.assertEqual(deploy.STATIC_URL, 'https://s3.amazonaws.com/mycollege.prod.platform.static/')

    def test_serve_local_skips_s3(self):
        # WHEN
        deploy = given_config_loaded('deploy', {'PROJECT_SERVE_LOCAL': 'True'})

        # THEN
        self.assertEqual(deploy.STORAGES['default']['BACKEND'], 'django.core.files.storage.FileSystemStorage')
        self.assertEqual(deploy.STATIC_URL, '/static/')
        self.assertFalse(hasattr(deploy, 'AWS_MEDIA_STORAGE_BUCKET_NAME'))

    def test_oauth_providers_unset_enables_all(self):
        # WHEN
        common = given_config_loaded('common')

        # THEN
        self.assertIsNone(common.OAUTH_PROVIDERS)

    def test_oauth_providers_empty_enables_none(self):
        # WHEN
        common = given_config_loaded('common', {'PLATFORM_OAUTH_PROVIDERS': ''})

        # THEN
        self.assertEqual(common.OAUTH_PROVIDERS, [])

    def test_oauth_providers_subset(self):
        # WHEN
        common = given_config_loaded('common', {'PLATFORM_OAUTH_PROVIDERS': ' google, apple ,'})

        # THEN
        self.assertEqual(common.OAUTH_PROVIDERS, ['google', 'apple'])

    def test_deploy_with_firebase_keeps_oauth_and_push(self):
        # WHEN
        deploy = given_config_loaded('deploy', {**FIREBASE_ENV, 'PLATFORM_OAUTH_PROVIDERS': 'google'})

        # THEN
        self.assertEqual(deploy.OAUTH_PROVIDERS, ['google'])
        self.assertFalse(deploy.DISABLE_PUSH)

    def test_deploy_without_firebase_disables_oauth_and_push(self):
        # WHEN
        deploy = given_config_loaded('deploy', {'PLATFORM_OAUTH_PROVIDERS': 'google'})

        # THEN
        self.assertEqual(deploy.OAUTH_PROVIDERS, [])
        self.assertEqual(deploy.common.CONFIGURED_OAUTH_PROVIDERS, ['google'])
        self.assertTrue(deploy.DISABLE_PUSH)

    def test_deploy_with_firebase_and_push_disabled(self):
        # WHEN
        deploy = given_config_loaded('deploy', {**FIREBASE_ENV, 'PROJECT_DISABLE_PUSH': 'True'})

        # THEN
        self.assertTrue(deploy.DISABLE_PUSH)
        self.assertIsNone(deploy.OAUTH_PROVIDERS)

    def test_local_without_firebase_disables_oauth_and_push(self):
        # WHEN
        local = given_config_loaded('local', {'ENVIRONMENT': 'local'})

        # THEN
        self.assertEqual(local.OAUTH_PROVIDERS, [])
        self.assertTrue(local.DISABLE_PUSH)

    def test_deploy_cloudwatch_metrics_enabled_by_default(self):
        # WHEN
        deploy = given_config_loaded('deploy')

        # THEN
        self.assertTrue(deploy.CLOUDWATCH_METRICS_ENABLED)

    def test_deploy_cloudwatch_metrics_disabled_from_environment(self):
        # WHEN
        deploy = given_config_loaded('deploy', {'PLATFORM_CLOUDWATCH_METRICS_ENABLED': 'False'})

        # THEN
        self.assertFalse(deploy.CLOUDWATCH_METRICS_ENABLED)
