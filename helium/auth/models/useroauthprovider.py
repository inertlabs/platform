from django.conf import settings
from django.db import models

from helium.common import enums


class UserOAuthProvider(models.Model):
    """
    Tracks which OAuth providers a user has linked to their account.
    Allows users to have multiple authentication methods and switch between providers.
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='oauth_providers',
        help_text='The user this OAuth provider is linked to.'
    )

    provider = models.CharField(
        max_length=50,
        choices=enums.OAUTH_PROVIDER_CHOICES,
        help_text='The OAuth provider.'
    )

    provider_user_id = models.CharField(
        max_length=255,
        help_text='The unique user ID from the OAuth provider.'
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        help_text='When this provider was first linked to the account.'
    )

    last_used_at = models.DateTimeField(
        auto_now=True,
        help_text='When this provider was last used to sign in.'
    )

    encrypted_refresh_token = models.TextField(
        blank=True, null=True,
        help_text="The provider's refresh token, encrypted, so the sign-in can be revoked."
    )

    client_id = models.CharField(
        max_length=255, blank=True, null=True,
        help_text='The client ID the refresh token was issued to.'
    )

    class Meta:
        unique_together = [
            ('user', 'provider'),
            ('provider', 'provider_user_id'),
        ]
        ordering = ['-created_at']
        verbose_name = 'Linked sign-in account'
        verbose_name_plural = 'Linked sign-in accounts'

    def __str__(self):
        return f"{self.user.username} - {self.get_provider_display()}"
