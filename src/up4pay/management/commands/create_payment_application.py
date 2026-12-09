import secrets

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_slug
from django.core.exceptions import ValidationError
from up4pay.models import PaymentApplication


class Command(BaseCommand):
    help = 'Cria uma aplicação consumidora e mostra a chave uma única vez.'

    def add_arguments(self, parser):
        parser.add_argument('code')
        parser.add_argument('--name', default='')
        parser.add_argument('--rotate', action='store_true', help='Revoga a chave anterior.')

    def handle(self, code, name, rotate, **options):
        try:
            validate_slug(code)
        except ValidationError:
            raise CommandError('Código inválido.')
        if code in getattr(settings, 'UP4PAY_RESERVED_APPLICATION_CODES', ()) or len(code) > 60:
            raise CommandError('Código reservado ou demasiado longo.')
        app, created = PaymentApplication.objects.get_or_create(code=code, defaults={'name': name or code})
        if not created and not rotate:
            raise CommandError('Aplicação já existe. Use --rotate para substituir a chave.')
        secret = secrets.token_urlsafe(32)
        app.api_key_hash = make_password(secret)
        app.save(update_fields=['api_key_hash'])
        self.stdout.write(f'PaymentKey {code}.{secret}')
