from django.core.management.base import BaseCommand
from up4pay.services import reconcile_payments


class Command(BaseCommand):
    help = 'Reconcilia cobranças pendentes de todas as aplicações.'

    def add_arguments(self, parser):
        parser.add_argument('--application')
        parser.add_argument('--limit', type=int, default=100)

    def handle(self, application, limit, **options):
        for charge in reconcile_payments(application=application, limit=limit):
            self.stdout.write(f'{charge.pk}: {charge.status}')
