from django.contrib.auth.hashers import check_password
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed
from ..models import PaymentApplication


class ApplicationKeyAuthentication(BaseAuthentication):
    """Authorization: PaymentKey application-code.secret (backend only)."""
    def authenticate(self, request):
        parts = get_authorization_header(request).split()
        if not parts:
            return None
        if len(parts) != 2 or parts[0].lower() != b'paymentkey':
            raise AuthenticationFailed('Use uma chave da aplicação de pagamentos.')
        try:
            code, secret = parts[1].decode('ascii').split('.', 1)
        except (ValueError, UnicodeError):
            raise AuthenticationFailed('Chave inválida.')
        app = PaymentApplication.objects.filter(pk=code, is_active=True).first()
        if app is None or not app.api_key_hash or not check_password(secret, app.api_key_hash):
            raise AuthenticationFailed('Chave inválida ou desactivada.')
        return app, app

    def authenticate_header(self, request):
        return 'PaymentKey'
