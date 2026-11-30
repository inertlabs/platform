from django.apps import AppConfig
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


class AuthConfig(AppConfig):
    name = 'helium.auth'
    label = 'helium_auth'
    verbose_name = 'Authentication'
    default_auto_field = 'django.db.models.AutoField'

    def ready(self):
        # noinspection PyUnresolvedReferences
        import helium.auth.handlers

        from helium.auth.models import UserOAuthProvider

        unknown_providers = set(settings.CONFIGURED_OAUTH_PROVIDERS or []) - {provider for provider, _ in
                                                                               UserOAuthProvider.PROVIDER_CHOICES}
        if unknown_providers:
            raise ImproperlyConfigured(f"PLATFORM_OAUTH_PROVIDERS has unknown providers: "
                                       f"{', '.join(sorted(unknown_providers))}")
