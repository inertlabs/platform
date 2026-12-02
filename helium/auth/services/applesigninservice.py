import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request

import jwt
from cryptography.fernet import InvalidToken
from django.conf import settings

from helium.auth.models import UserOAuthProvider
from helium.common.utils import cryptoutils, metricutils
from helium.common.utils.commonutils import HeliumError
from helium.common.utils.httputils import urlopen_secure

logger = logging.getLogger(__name__)

_APPLE_ID_URL = 'https://appleid.apple.com'
_CLIENT_SECRET_LIFETIME_SECONDS = 300


class AppleSignInError(HeliumError):
    """Raised when a Sign in with Apple request can't be made or Apple refuses it."""

    def __init__(self, message, original_error=None):
        self.original_error = original_error
        super().__init__(message)


def is_configured() -> bool:
    """
    :return: whether the Sign in with Apple key and the token encryption key are both set.
    """
    return bool(settings.APPLE_SIGN_IN_PRIVATE_KEY and settings.OAUTH_TOKEN_ENCRYPTION_KEY)


def store_refresh_token(oauth_provider_id: int, authorization_code: str) -> bool:
    """
    Exchange Apple's one-time authorization code for a refresh token and store it, encrypted, on the Apple provider.
    An Apple failure is logged and counted, never raised: the provider stays non-revocable until the next Apple sign-in
    on iOS.

    :param oauth_provider_id: the Apple `UserOAuthProvider` to store the token on.
    :param authorization_code: the authorization code Apple gave the client at sign-in.
    :return: whether a token was stored.
    """
    client_id = settings.APPLE_CLIENT_ID
    try:
        response = _post('/auth/token', {
            'client_id': client_id,
            'client_secret': _client_secret(client_id),
            'code': authorization_code,
            'grant_type': 'authorization_code',
        })
        refresh_token = response.get('refresh_token')
        if not refresh_token:
            raise AppleSignInError('Apple returned no refresh token')
    except AppleSignInError as e:
        logger.warning(f'Apple refresh token not stored for OAuth provider {oauth_provider_id}: {e}')
        metricutils.increment('external.apple.failed', extra_tags=['operation:exchange_code'])
        return False

    updated = UserOAuthProvider.objects.filter(pk=oauth_provider_id).update(
        encrypted_refresh_token=cryptoutils.encrypt(refresh_token), client_id=client_id)
    if updated:
        logger.info(f'Stored Apple refresh token for OAuth provider {oauth_provider_id}')
    return bool(updated)


def revoke_refresh_token(encrypted_refresh_token: str, client_id: str) -> bool:
    """
    Revoke a stored Apple refresh token. An Apple failure is logged and counted, never raised.

    :param encrypted_refresh_token: the token as stored on the `UserOAuthProvider`.
    :param client_id: the client ID the token was issued to.
    :return: whether Apple accepted the revocation.
    """
    try:
        _post('/auth/revoke', {
            'client_id': client_id,
            'client_secret': _client_secret(client_id),
            'token': _decrypt(encrypted_refresh_token),
            'token_type_hint': 'refresh_token',
        })
    except AppleSignInError as e:
        logger.warning(f'Apple refresh token not revoked: {e}')
        metricutils.increment('external.apple.failed', extra_tags=['operation:revoke'])
        return False

    logger.info('Revoked Apple refresh token')
    return True


def _client_secret(client_id):
    if not is_configured():
        raise AppleSignInError('Sign in with Apple is not configured')

    issued_at = int(time.time())
    try:
        return jwt.encode({
            'iss': settings.APPLE_TEAM_ID,
            'iat': issued_at,
            'exp': issued_at + _CLIENT_SECRET_LIFETIME_SECONDS,
            'aud': _APPLE_ID_URL,
            'sub': client_id,
        }, settings.APPLE_SIGN_IN_PRIVATE_KEY, algorithm='ES256', headers={'kid': settings.APPLE_SIGN_IN_KEY_ID})
    except (ValueError, TypeError, jwt.PyJWTError) as e:
        raise AppleSignInError('Sign in with Apple key is invalid', original_error=e) from e


def _decrypt(encrypted_refresh_token):
    try:
        return cryptoutils.decrypt(encrypted_refresh_token)
    except InvalidToken as e:
        raise AppleSignInError('Stored refresh token could not be decrypted', original_error=e) from e


def _post(path, data):
    request = urllib.request.Request(
        f'{_APPLE_ID_URL}{path}',
        data=urllib.parse.urlencode(data).encode('utf-8'),
        headers={'Content-Type': 'application/x-www-form-urlencoded'},
        method='POST',
    )
    try:
        with urlopen_secure(request) as response:
            body = response.read()
            return json.loads(body.decode('utf-8')) if body else {}
    except urllib.error.HTTPError as e:
        error = ''
        try:
            error = json.loads(e.read().decode('utf-8')).get('error', '')
        except Exception:
            pass
        raise AppleSignInError(f'Apple returned HTTP {e.code} {error}'.rstrip(), original_error=e) from e
    except (urllib.error.URLError, TimeoutError) as e:
        raise AppleSignInError(f'Apple transport failure: {e}', original_error=e) from e
    except ValueError as e:
        raise AppleSignInError('Apple returned an unreadable response', original_error=e) from e
