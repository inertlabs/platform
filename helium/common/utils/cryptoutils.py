import uuid

from cryptography.fernet import Fernet
from django.conf import settings


def encrypt(value: str) -> str:
    """
    Encrypt a string with the OAuth token encryption key.

    :param value: the plain text to encrypt.
    :return: the Fernet token, as text.
    """
    return Fernet(settings.OAUTH_TOKEN_ENCRYPTION_KEY).encrypt(value.encode('utf-8')).decode('ascii')


def decrypt(value: str) -> str:
    """
    Decrypt a string encrypted by :func:`encrypt`.

    :param value: the Fernet token, as text.
    :return: the plain text.
    :raises cryptography.fernet.InvalidToken: when the value wasn't encrypted with the current key.
    """
    return Fernet(settings.OAUTH_TOKEN_ENCRYPTION_KEY).decrypt(value.encode('ascii')).decode('utf-8')


def generate_secret_token() -> str:
    """
    Generate a token for a secret URL.

    :return: 32 hex characters.
    """
    return uuid.uuid4().hex
