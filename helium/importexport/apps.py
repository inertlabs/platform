from django.apps import AppConfig


class ImportExportConfig(AppConfig):
    name = 'helium.importexport'
    verbose_name = 'Import/Export'
    default_auto_field = 'django.db.models.AutoField'

    def ready(self):
        import helium.importexport.handlers  # noqa: F401
