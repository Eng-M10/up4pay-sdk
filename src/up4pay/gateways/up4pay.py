"""Up4Pay public v1 contract: API-key Bearer auth, charges and status queries."""
from decimal import Decimal, InvalidOperation
import re
from urllib.parse import quote, urlparse

import requests
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from ..validation.phone import normalize_phone
from ..contracts import GatewayResult, GatewayCheckResult
from ..contracts.results import PROVIDER_STATUS


def resolve_base_url(value):
    base_url = value.strip().rstrip('/')
    parsed = urlparse(base_url)
    if parsed.scheme != 'https' or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ImproperlyConfigured('UP4PAY_BASE_URL deve ser um URL HTTPS válido.')
    if not parsed.path:
        base_url += '/api/v1'
    elif parsed.path == '/api':
        base_url += '/v1'
    return base_url


def resolve_credentials():
    token = getattr(settings, 'UP4PAY_BEARER_TOKEN', '').strip()
    if token.lower().startswith('bearer '):
        token = token[7:].strip()
    if not token:
        public = getattr(settings, 'UP4PAY_PUBLIC_KEY', '').strip()
        secret = getattr(settings, 'UP4PAY_SECRET_KEY', '').strip()
        if public and secret:
            token = f'{public}:{secret}'
        elif public or secret:
            raise ImproperlyConfigured('Configure UP4PAY_PUBLIC_KEY e UP4PAY_SECRET_KEY em conjunto.')
    if not token:
        raise ImproperlyConfigured('Configure as credenciais Up4Pay no backend.')
    public, separator, secret = token.partition(':')
    if not separator or not public.startswith('up4_') or not secret or any(char.isspace() for char in token):
        raise ImproperlyConfigured('A credencial Up4Pay deve ser chave_publica:segredo; não use um JWT do portal.')
    return token


class Up4PayGateway:
    def __init__(self, provider='MPESA', base_url=None):
        self.provider = provider.upper()
        if self.provider not in {'MPESA', 'EMOLA', 'MKESH'}:
            raise ValueError('Método não suportado.')
        self.base_url = resolve_base_url(base_url or getattr(settings, 'UP4PAY_BASE_URL', ''))
        self.token = resolve_credentials()
        self.timeout = getattr(settings, 'UP4PAY_TIMEOUT', 30)

    @property
    def headers(self):
        return {'Authorization': f'Bearer {self.token}', 'Accept': 'application/json'}

    def prepare(self, reference, amount, payer_phone, description='', *, idempotency_key=None, metadata=None):
        try:
            amount = Decimal(str(amount))
            if (not amount.is_finite() or amount <= 0 or amount > Decimal('9999999999.99')
                    or amount != amount.quantize(Decimal('0.01'))):
                raise ValueError('Valor inválido; use até duas casas decimais.')
        except InvalidOperation:
            raise ValueError('Valor inválido.')
        reference = str(reference)
        if len(reference) > 80 or (not reference and not idempotency_key):
            raise ValueError('Referência interna inválida (máximo 80 caracteres).')
        return {
            'canal': self.provider,
            'msisdn': normalize_phone(payer_phone), 'valor': f'{amount:.2f}',
            'idempotency_key': idempotency_key or f'lineup-{reference}',
            'referencia': reference,
            'descricao': (description or 'Pagamento')[:160],
            'metadata': metadata if metadata is not None else {'payment_reference': reference, 'provider': self.provider},
        }

    def _request(self, method, path, payload=None, *, known_reference=''):
        try:
            kwargs = {'headers': self.headers, 'timeout': self.timeout, 'allow_redirects': False}
            if payload is not None:
                kwargs['json'] = payload
            response = requests.request(method, self.base_url + path, **kwargs)
            if response.status_code in {401, 403}:
                return GatewayResult('pending', detail='Credenciais Up4Pay rejeitadas. Verifique a chave e o segredo no backend.')
            if response.status_code == 409:
                return GatewayResult('pending', detail='Conflito de idempotência na Up4Pay. Reconcilie antes de tentar outra cobrança.')
            if response.status_code == 429:
                return GatewayResult('pending', detail='Limite de pedidos Up4Pay atingido. Consulte novamente mais tarde.')
            if method == 'GET' and response.status_code == 404:
                return GatewayResult('pending', detail='Referência ainda não encontrada na Up4Pay. Verifique com o suporte.')
            data = response.json()
            if not isinstance(data, dict):
                return GatewayResult('pending', detail='Resposta inválida do gateway.')
            if not 200 <= response.status_code < 300:
                # Public v1 validation/refusal errors occur before charging. A timeout,
                # a conflict or an unrecognised error is never treated as a decline.
                error = data.get('erro')
                refused = isinstance(error, dict) and error.get('codigo') == 'recusado'
                invalid = bool(set(data).intersection({'msisdn', 'canal', 'valor', 'idempotency_key', 'descricao', 'referencia', 'metadata', 'non_field_errors'}))
                if method == 'POST' and response.status_code == 400 and (refused or invalid):
                    return GatewayResult('failed', detail='Cobrança recusada pela Up4Pay. Verifique o telefone, a carteira e os dados enviados.')
                return GatewayResult('pending', detail='Resultado incerto; consulte novamente.')
        except (requests.RequestException, ValueError):
            return GatewayResult('pending', detail='Sem confirmação do gateway; consulte novamente.')
        state = str(data.get('estado', '')).upper()
        status = PROVIDER_STATUS.get(state, 'pending')
        reference = str(data.get('referencia') or known_reference)
        # A documented terminal failure can be returned before a charge reference
        # exists. This is different from a timeout or an unrecognised response.
        if not reference and status == 'failed':
            return GatewayResult('failed', detail=str(data.get('estado_texto') or 'O provedor reportou uma falha no pagamento.')[:300],
                                 provider_state=state)
        if not reference or len(reference) > 150 or not re.fullmatch(r'[A-Za-z0-9._-]+', reference) or reference in {'.', '..'}:
            return GatewayResult('pending', detail='Resposta sem referência Up4Pay válida; reconcilie com suporte.')
        return GatewayResult(status, reference, str(data.get('estado_texto') or '')[:300], state,
                             str(data.get('referencia_do_provedor') or '')[:150])

    def initiate_payment(self, reference, amount, payer_phone, description='', *, idempotency_key=None, metadata=None):
        return self._request('POST', '/cobrancas/', self.prepare(reference, amount, payer_phone, description,
                              idempotency_key=idempotency_key, metadata=metadata))

    def query_payment(self, reference):
        reference = str(reference)
        if not re.fullmatch(r'[A-Za-z0-9._-]{1,150}', reference) or reference in {'.', '..'}:
            raise ValueError('Referência Up4Pay inválida.')
        return self._request('GET', '/cobrancas/' + quote(reference, safe='') + '/', known_reference=reference)

    def check_connection(self):
        """Authenticated, read-only check. Never creates a charge or requests a PIN."""
        try:
            response = requests.request('GET', self.base_url + '/metodos/', headers=self.headers,
                                        timeout=self.timeout, allow_redirects=False)
            if response.status_code in {401, 403}:
                return GatewayCheckResult(False, 'Credenciais rejeitadas; use chave_publica:segredo da API Up4Pay.', response.status_code)
            if not 200 <= response.status_code < 300:
                return GatewayCheckResult(False, 'A Up4Pay não está disponível neste endereço/ambiente.', response.status_code)
            data = response.json()
            if not isinstance(data, dict) or not isinstance(data.get('metodos'), list):
                return GatewayCheckResult(False, 'A resposta não corresponde à API Up4Pay.', response.status_code)
            return GatewayCheckResult(True, 'Ligação e autenticação Up4Pay verificadas sem criar cobranças.', response.status_code)
        except (requests.RequestException, ValueError):
            return GatewayCheckResult(False, 'Não foi possível obter uma resposta válida da Up4Pay; verifique rede, DNS e URL.')
