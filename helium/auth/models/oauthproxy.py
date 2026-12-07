from oauth2_provider.models import AccessToken, Application, Grant, RefreshToken


class OAuthApplicationProxy(Application):
    class Meta:
        proxy = True
        app_label = 'helium_auth'
        verbose_name = 'OAuth application'
        verbose_name_plural = 'OAuth applications'


class OAuthAccessTokenProxy(AccessToken):
    class Meta:
        proxy = True
        app_label = 'helium_auth'
        verbose_name = 'OAuth access token'
        verbose_name_plural = 'OAuth access tokens'


class OAuthRefreshTokenProxy(RefreshToken):
    class Meta:
        proxy = True
        app_label = 'helium_auth'
        verbose_name = 'OAuth refresh token'
        verbose_name_plural = 'OAuth refresh tokens'


class OAuthGrantProxy(Grant):
    class Meta:
        proxy = True
        app_label = 'helium_auth'
        verbose_name = 'OAuth grant'
        verbose_name_plural = 'OAuth grants'
