from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError
from up4pay.gateways.up4pay import Up4PayGateway


class Command(BaseCommand):
    help = 'Verifica URL, autenticação e conectividade Up4Pay sem iniciar cobranças.'

    def handle(self, *args, **options):
        try:
            gateway = Up4PayGateway()
        except ImproperlyConfigured as exc:
            raise CommandError(str(exc))
        result = gateway.check_connection()
        self.stdout.write(f'Up4Pay: {gateway.base_url}')
        if result.http_status is not None:
            self.stdout.write(f'HTTP: {result.http_status}')
        if not result.success:
            raise CommandError(result.detail)
        self.stdout.write(self.style.SUCCESS(result.detail))
