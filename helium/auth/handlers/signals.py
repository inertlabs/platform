from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models.signals import post_save, pre_delete
from django.dispatch import receiver
from oauth2_provider.signals import app_authorized

from helium.auth.models import UserOAuthProvider
from helium.auth.services import oauthservice
from helium.auth.tasks import revoke_apple_refresh_token
from helium.common.utils import taskutils
from helium.planner.services import reminderservice


@receiver(post_save, sender=get_user_model())
def post_save_user(sender, instance, created, **kwargs):
    """
    After a user is created, one-to-one references to profile and settings models must be created to finish
    provisioning the new user.
    """
    if created:
        get_user_model().objects.create_references(instance, reminderservice.default_reminder_type())


@receiver(app_authorized)
def oauth_token_issued(sender, request, token, **kwargs):
    """
    After a connector is issued an OAuth token (or refreshes one), count it as the user's activity.
    """
    oauthservice.record_token_issued(token, request)


@receiver(pre_delete, sender=UserOAuthProvider)
def pre_delete_oauth_provider(sender, instance, **kwargs):
    """
    Before an Apple sign-in is removed from an account, however it's removed, revoke its stored refresh token.
    """
    if not instance.encrypted_refresh_token:
        return

    encrypted_refresh_token, client_id = instance.encrypted_refresh_token, instance.client_id
    transaction.on_commit(lambda: taskutils.safe_apply_async(revoke_apple_refresh_token,
                                                             args=(encrypted_refresh_token, client_id),
                                                             priority=settings.CELERY_PRIORITY_LOW))
