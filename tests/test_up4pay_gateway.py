from io import StringIO
from unittest.mock import Mock, patch

import requests
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.test import SimpleTestCase, override_settings

from up4pay.gateways.up4pay import Up4PayGateway


@override_settings(UP4PAY_BASE_URL='https://up4pay-test.updigital.co.mz',
                   UP4PAY_BEARER_TOKEN='up4_pk_test:sk_test-secret',
                   UP4PAY_PUBLIC_KEY='', UP4PAY_SECRET_KEY='', UP4PAY_TIMEOUT=5)
class Up4PayContractTests(SimpleTestCase):
    def test_root_url_and_public_contract_payload(self):
        gateway = Up4PayGateway('emola')
        self.assertEqual(gateway.base_url, 'https://up4pay-test.updigital.co.mz/api/v1')
        payload = gateway.prepare('internal-123', '123.45', '+258 86 000 0001', 'a' * 200)
        self.assertEqual(payload['canal'], 'EMOLA')
        self.assertEqual(payload['referencia'], 'internal-123')
        self.assertEqual(payload['valor'], '123.45')
        self.assertEqual(payload['msisdn'], '860000001')
        self.assertEqual(len(payload['descricao']), 160)
        self.assertEqual(payload['idempotency_key'], 'lineup-internal-123')

    @override_settings(UP4PAY_BEARER_TOKEN='', UP4PAY_PUBLIC_KEY='up4_pk_pair', UP4PAY_SECRET_KEY='sk_pair')
    def test_public_and_secret_key_pair(self):
        del settings.UP4PAY_BEARER_TOKEN
        self.assertEqual(Up4PayGateway().headers['Authorization'], 'Bearer up4_pk_pair:sk_pair')

    @override_settings(UP4PAY_BEARER_TOKEN='Bearer up4_pk_test:sk_test-secret')
    def test_does_not_duplicate_bearer_prefix(self):
        self.assertEqual(Up4PayGateway().headers['Authorization'], 'Bearer up4_pk_test:sk_test-secret')

    def test_invalid_credentials_and_url_fail_before_network(self):
        for credential in ['', 'a-portal-jwt', 'up4_pk_incomplete:', 'up4_pk_test:bad\nheader']:
            with self.subTest(credential_type='invalid'), override_settings(UP4PAY_BEARER_TOKEN=credential):
                with self.assertRaises(ImproperlyConfigured):
                    Up4PayGateway()
        with override_settings(UP4PAY_BASE_URL='http://example.test'):
            with self.assertRaises(ImproperlyConfigured):
                Up4PayGateway()

    def test_invalid_amount_precision_and_reference_rejected(self):
        gateway = Up4PayGateway()
        for amount in ['0', '-1', '1.001', 'NaN', 'Infinity', '10000000000.00']:
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                gateway.prepare('ref', amount, '840000001')
        with self.assertRaises(ValueError):
            gateway.query_payment('../another-endpoint')

    @patch('up4pay.gateways.up4pay.requests.request')
    def test_create_201_and_get_use_correct_endpoint_and_headers(self, send):
        send.return_value = Mock(status_code=201)
        send.return_value.json.return_value = {'estado': 'CRIADO', 'referencia': 'UP4-123'}
        gateway = Up4PayGateway()
        result = gateway.initiate_payment('internal', '50', '840000001')
        self.assertEqual(result.status, 'pending')
        self.assertEqual(result.reference, 'UP4-123')
        args, kwargs = send.call_args
        self.assertEqual(args, ('POST', gateway.base_url + '/cobrancas/'))
        self.assertEqual(kwargs['headers']['Authorization'], 'Bearer up4_pk_test:sk_test-secret')
        self.assertEqual(kwargs['json']['canal'], 'MPESA')
        self.assertFalse(kwargs['allow_redirects'])
        send.return_value.status_code = 200
        gateway.query_payment('UP4-123')
        self.assertEqual(send.call_args.args, ('GET', gateway.base_url + '/cobrancas/UP4-123/'))
        self.assertNotIn('json', send.call_args.kwargs)

    @patch('up4pay.gateways.up4pay.requests.request')
    def test_up4pay_statuses(self, send):
        send.return_value = Mock(status_code=200)
        for state, expected in [('CRIADO', 'pending'), ('PENDENTE', 'pending'), ('AMBIGUO', 'pending'),
                                ('CONFIRMADO', 'confirmed'), ('FALHADO', 'failed'),
                                ('EXPIRADO', 'failed'), ('REVERTIDO', 'reversed')]:
            send.return_value.json.return_value = {'estado': state, 'referencia': 'UP4-123'}
            self.assertEqual(Up4PayGateway().query_payment('UP4-123').status, expected)

    @patch('up4pay.gateways.up4pay.requests.request')
    def test_400_documented_refusal_is_distinct_from_uncertain_errors(self, send):
        send.return_value = Mock(status_code=400)
        send.return_value.json.return_value = {'erro': {'codigo': 'recusado', 'campo': 'canal', 'mensagem': 'Carteira incompatível'}}
        self.assertEqual(Up4PayGateway().initiate_payment('ref', '50', '840000001').status, 'failed')
        self.assertEqual(Up4PayGateway().query_payment('UP4-123').status, 'pending')
        for code in [401, 403, 409, 429, 500, 503]:
            send.return_value.status_code = code
            self.assertEqual(Up4PayGateway().initiate_payment('ref', '50', '840000001').status, 'pending')

    @patch('up4pay.gateways.up4pay.requests.request')
    def test_timeout_invalid_json_or_missing_reference_never_confirms(self, send):
        send.side_effect = requests.Timeout()
        self.assertEqual(Up4PayGateway().query_payment('UP4-123').status, 'pending')
        send.side_effect = None
        send.return_value = Mock(status_code=200)
        send.return_value.json.side_effect = ValueError('not-json')
        self.assertEqual(Up4PayGateway().query_payment('UP4-123').status, 'pending')
        send.return_value.json.side_effect = None
        send.return_value.json.return_value = {'estado': 'CONFIRMADO'}
        self.assertEqual(Up4PayGateway().initiate_payment('ref', '50', '840000001').status, 'pending')

    @patch('up4pay.gateways.up4pay.requests.request')
    def test_terminal_failure_without_new_reference_is_not_left_pending(self, send):
        send.return_value = Mock(status_code=200)
        for state in ['FALHADO', 'EXPIRADO', 'CANCELADO']:
            with self.subTest(state=state):
                send.return_value.json.return_value = {'estado': state, 'estado_texto': 'Carteira recusou a operação.'}
                created = Up4PayGateway().initiate_payment('ref', '50', '840000001')
                self.assertEqual(created.status, 'failed')
                self.assertEqual(created.reference, '')
                self.assertEqual(created.detail, 'Carteira recusou a operação.')
                queried = Up4PayGateway().query_payment('UP4-123')
                self.assertEqual(queried.status, 'failed')
                self.assertEqual(queried.reference, 'UP4-123')

    @patch('up4pay.gateways.up4pay.requests.request')
    def test_query_uses_known_reference_but_rejects_an_invalid_reference(self, send):
        send.return_value = Mock(status_code=200)
        send.return_value.json.return_value = {'estado': 'CONFIRMADO'}
        result = Up4PayGateway().query_payment('UP4-123')
        self.assertEqual(result.status, 'confirmed')
        self.assertEqual(result.reference, 'UP4-123')
        send.return_value.json.return_value = {'estado': 'FALHADO', 'referencia': '../bad'}
        self.assertEqual(Up4PayGateway().query_payment('UP4-123').status, 'pending')

    @patch('up4pay.gateways.up4pay.requests.request')
    def test_connection_command_only_gets_methods_and_never_prints_credentials(self, send):
        send.return_value = Mock(status_code=200)
        send.return_value.json.return_value = {'metodos': []}
        output = StringIO()
        call_command('check_up4pay', stdout=output)
        self.assertIn('HTTP: 200', output.getvalue())
        self.assertNotIn('sk_test-secret', output.getvalue())
        self.assertEqual(send.call_args.args, ('GET', 'https://up4pay-test.updigital.co.mz/api/v1/metodos/'))
