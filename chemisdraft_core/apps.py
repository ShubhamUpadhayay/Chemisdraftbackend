from django.apps import AppConfig

class ChemisdraftCoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'chemisdraft_core'
    verbose_name = 'ChemisDraft Core'

    def ready(self):
        import chemisdraft_core.signals