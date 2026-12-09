from django.apps import AppConfig


class PaymentsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'up4pay'
    label = 'payments'
    verbose_name = 'Pagamentos'

    def ready(self):
        from .api import schema  # noqa: F401
