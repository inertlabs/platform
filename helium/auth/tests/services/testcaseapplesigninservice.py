from unittest.mock import patch

import jwt
from django.test import TestCase, override_settings

from helium.auth.services import applesigninservice
from helium.auth.tests.helpers import applehelper, userhelper
from helium.common.utils import cryptoutils


class TestCaseAppleSignInService(TestCase):
    def setUp(self):
        self.enterContext(applehelper.given_apple_sign_in_configured())
        self.mock_urlopen = self.enterContext(patch('helium.auth.services.applesigninservice.urlopen_secure'))

    def test_store_refresh_token_saves_it_encrypted(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        oauth_provider = user.oauth_providers.create(provider='apple', provider_user_id='apple-uid')
        self.mock_urlopen.return_value = applehelper.given_apple_responds({'refresh_token': 'apple-refresh-token'})

        # WHEN
        stored = applesigninservice.store_refresh_token(oauth_provider.pk, 'one-time-code')

        # THEN
        self.assertTrue(stored)
        oauth_provider.refresh_from_db()
        self.assertNotEqual('apple-refresh-token', oauth_provider.encrypted_refresh_token)
        self.assertEqual('apple-refresh-token', cryptoutils.decrypt(oauth_provider.encrypted_refresh_token))
        self.assertEqual('com.heliumedu.heliumapp', oauth_provider.client_id)
        [(url, form)] = applehelper.apple_calls(self.mock_urlopen)
        self.assertEqual('https://appleid.apple.com/auth/token', url)
        self.assertEqual('authorization_code', form['grant_type'])
        self.assertEqual('one-time-code', form['code'])
        self.assertEqual('com.heliumedu.heliumapp', form['client_id'])

    def test_client_secret_is_signed_for_apple(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        oauth_provider = user.oauth_providers.create(provider='apple', provider_user_id='apple-uid')
        self.mock_urlopen.return_value = applehelper.given_apple_responds({'refresh_token': 'apple-refresh-token'})

        # WHEN
        applesigninservice.store_refresh_token(oauth_provider.pk, 'one-time-code')

        # THEN
        [(_, form)] = applehelper.apple_calls(self.mock_urlopen)
        header = jwt.get_unverified_header(form['client_secret'])
        claims = jwt.decode(form['client_secret'], options={'verify_signature': False})
        self.assertEqual('ES256', header['alg'])
        self.assertEqual('YZS9U3N97N', header['kid'])
        self.assertEqual('SHY4MCK827', claims['iss'])
        self.assertEqual('com.heliumedu.heliumapp', claims['sub'])
        self.assertEqual('https://appleid.apple.com', claims['aud'])

    def test_store_refresh_token_refused_stores_nothing(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        oauth_provider = user.oauth_providers.create(provider='apple', provider_user_id='apple-uid')
        self.mock_urlopen.side_effect = applehelper.given_apple_refuses()

        # WHEN
        stored = applesigninservice.store_refresh_token(oauth_provider.pk, 'expired-code')

        # THEN
        self.assertFalse(stored)
        oauth_provider.refresh_from_db()
        self.assertIsNone(oauth_provider.encrypted_refresh_token)

    def test_revoke_refresh_token_sends_the_decrypted_token(self):
        # GIVEN
        self.mock_urlopen.return_value = applehelper.given_apple_responds()

        # WHEN
        revoked = applesigninservice.revoke_refresh_token(cryptoutils.encrypt('apple-refresh-token'),
                                                          'com.heliumedu.heliumapp')

        # THEN
        self.assertTrue(revoked)
        [(url, form)] = applehelper.apple_calls(self.mock_urlopen)
        self.assertEqual('https://appleid.apple.com/auth/revoke', url)
        self.assertEqual('apple-refresh-token', form['token'])
        self.assertEqual('refresh_token', form['token_type_hint'])

    def test_revoke_refresh_token_refused_returns_false(self):
        # GIVEN
        self.mock_urlopen.side_effect = applehelper.given_apple_refuses(error='invalid_client')

        # WHEN
        revoked = applesigninservice.revoke_refresh_token(cryptoutils.encrypt('apple-refresh-token'),
                                                          'com.heliumedu.heliumapp')

        # THEN
        self.assertFalse(revoked)

    def test_revoke_refresh_token_encrypted_with_another_key_makes_no_call(self):
        # GIVEN
        encrypted_refresh_token = cryptoutils.encrypt('apple-refresh-token')

        # WHEN
        with applehelper.given_apple_sign_in_configured():
            revoked = applesigninservice.revoke_refresh_token(encrypted_refresh_token, 'com.heliumedu.heliumapp')

        # THEN
        self.assertFalse(revoked)
        self.mock_urlopen.assert_not_called()

    def test_not_configured_makes_no_call(self):
        # WHEN
        with override_settings(APPLE_SIGN_IN_PRIVATE_KEY=None):
            stored = applesigninservice.store_refresh_token(1, 'one-time-code')

        # THEN
        self.assertFalse(stored)
        self.mock_urlopen.assert_not_called()
