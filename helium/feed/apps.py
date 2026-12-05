from django.apps import AppConfig


class FeedConfig(AppConfig):
    name = 'helium.feed'
    verbose_name = 'Feed'
    default_auto_field = 'django.db.models.AutoField'

    def ready(self):
        import helium.feed.handlers  # noqa: F401
