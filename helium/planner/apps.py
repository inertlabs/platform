from django.apps import AppConfig


class PlannerConfig(AppConfig):
    name = 'helium.planner'
    verbose_name = 'Planner'
    default_auto_field = 'django.db.models.AutoField'

    def ready(self):
        import helium.planner.handlers  # noqa: F401
