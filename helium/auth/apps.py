from django.apps import AppConfig
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from helium.common import enums


class AuthConfig(AppConfig):
    name = 'helium.auth'
    label = 'helium_auth'
    verbose_name = 'Authentication'
    default_auto_field = 'django.db.models.AutoField'

    def ready(self):
        import helium.auth.handlers  # noqa: F401

        unknown_providers = set(settings.CONFIGURED_OAUTH_PROVIDERS or []) - {provider for provider, _ in
                                                                              enums.OAUTH_PROVIDER_CHOICES}
        if unknown_providers:
            raise ImproperlyConfigured(f"PLATFORM_OAUTH_PROVIDERS has unknown providers: "
                                       f"{', '.join(sorted(unknown_providers))}")
