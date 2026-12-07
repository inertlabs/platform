import io
import json
import urllib.error
from unittest.mock import MagicMock
from urllib.parse import parse_qsl

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.test import override_settings

from helium.auth.models import UserOAuthProvider
from helium.common import enums
from helium.common.utils import cryptoutils


def given_apple_sign_in_configured():
    private_key = ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode('ascii')
    return override_settings(APPLE_SIGN_IN_PRIVATE_KEY=private_key,
                             OAUTH_TOKEN_ENCRYPTION_KEY=Fernet.generate_key().decode('ascii'))


def given_apple_provider_with_refresh_token(user, refresh_token='apple-refresh-token', provider_user_id='apple-uid'):
    return UserOAuthProvider.objects.create(user=user, provider=enums.APPLE,
                                            provider_user_id=provider_user_id,
                                            encrypted_refresh_token=cryptoutils.encrypt(refresh_token),
                                            client_id='com.heliumedu.heliumapp')


def given_apple_responds(body=None):
    response = MagicMock()
    response.read.return_value = json.dumps(body or {}).encode('utf-8')
    response.__enter__.return_value = response
    return response


def given_apple_refuses(code=400, error='invalid_grant'):
    return urllib.error.HTTPError('https://appleid.apple.com', code, 'Bad Request', {},
                                  io.BytesIO(json.dumps({'error': error}).encode('utf-8')))


def apple_calls(mock_urlopen):
    return [(call.args[0].full_url, dict(parse_qsl(call.args[0].data.decode('utf-8'))))
            for call in mock_urlopen.call_args_list]
