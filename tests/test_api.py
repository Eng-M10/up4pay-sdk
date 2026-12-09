import uuid
from unittest.mock import patch, Mock
from django.contrib.auth.hashers import make_password
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from up4pay.contracts import GatewayResult
from up4pay.gateways.up4pay import Up4PayGateway
from up4pay.models import Charge, PaymentApplication


@override_settings(PAYMENTS_ENABLED=True, UP4PAY_BEARER_TOKEN='up4_pk_test:sk_test-only',
                   CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
class PaymentsAPITests(TestCase):
    def setUp(self):
        self.app = PaymentApplication.objects.create(code='shop', name='Shop', api_key_hash=make_password('test-secret'))
        self.other = PaymentApplication.objects.create(code='bookings', name='Bookings', api_key_hash=make_password('other-secret'))
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION='PaymentKey shop.test-secret')
        self.url = '/api/v1/payments/cobrancas/'
        self.data = {'idempotency_key': 'order-42-attempt-1', 'referencia': 'order-42', 'valor': '1650.00',
                     'canal': 'EMOLA', 'msisdn': '+258 86 000 0001',
                     'descricao': 'Encomenda 42', 'metadata': {'order': 42}}

    @patch.object(Up4PayGateway, 'initiate_payment', return_value=GatewayResult('pending', 'external'))
    def test_generic_charge_idempotency_and_isolation(self, initiate):
        result = self.client.post(self.url, self.data, format='json')
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(result.data['valor'], '1650.00')
        self.assertEqual(Charge.objects.get().payer_phone, '258860000001')
        self.assertEqual(self.client.post(self.url, self.data, format='json').data['referencia'], result.data['referencia'])
        self.assertEqual(initiate.call_count, 1)
        detail = self.url + result.data['referencia'] + '/'
        self.client.credentials(HTTP_AUTHORIZATION='PaymentKey bookings.other-secret')
        self.assertEqual(self.client.get(self.url).data['resultados'], [])
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.assertEqual(self.client.post(detail + 'consultar/', {}, format='json').status_code, 404)
        # Identical textual keys in separate apps are independent operations.
        self.assertEqual(self.client.post(self.url, self.data, format='json').status_code, 201)
        self.assertEqual(initiate.call_count, 2)

    @patch.object(Up4PayGateway, 'initiate_payment', return_value=GatewayResult('pending', 'external'))
    def test_changed_amount_and_second_pending_attempt_are_rejected(self, initiate):
        self.client.post(self.url, self.data, format='json')
        self.data['valor'] = '999.00'
        self.assertEqual(self.client.post(self.url, self.data, format='json').status_code, 400)
        self.data['idempotency_key'] = str(uuid.uuid4())
        self.assertEqual(self.client.post(self.url, self.data, format='json').status_code, 400)
        self.assertEqual(initiate.call_count, 1)

    @patch.object(Up4PayGateway, 'initiate_payment')
    def test_requires_valid_active_application_key(self, initiate):
        for header in ['', 'Bearer a-user-token', 'PaymentKey shop.invalid', 'PaymentKey nonexistent.secret']:
            self.client.credentials(HTTP_AUTHORIZATION=header)
            self.assertEqual(self.client.get(self.url).status_code, 401)
        self.app.is_active = False
        self.app.save()
        self.client.credentials(HTTP_AUTHORIZATION='PaymentKey shop.test-secret')
        self.assertEqual(self.client.post(self.url, self.data, format='json').status_code, 401)
        initiate.assert_not_called()

    @patch.object(Up4PayGateway, 'initiate_payment')
    def test_business_input_validation(self, initiate):
        for change in [{'valor': '0'}, {'valor': '-1'}, {'valor': '1.001'}, {'moeda': 'USD'},
                       {'msisdn': '123'}, {'canal': 'MPESA'}, {'canal': 'BANK'}, {'descricao': 'x' * 161},
                       {'metadata': {'large': 'x' * 4096}}]:
            response = self.client.post(self.url, {**self.data, **change}, format='json')
            self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(Charge.objects.exists())
        initiate.assert_not_called()

    @patch.object(Up4PayGateway, 'initiate_payment', return_value=GatewayResult('pending', 'external'))
    @patch.object(Up4PayGateway, 'query_payment', return_value=GatewayResult('confirmed', 'external'))
    def test_refresh_confirms_charge(self, query, initiate):
        result = self.client.post(self.url, self.data, format='json')
        refresh = self.url + result.data['referencia'] + '/consultar/'
        self.assertEqual(self.client.post(refresh, {}, format='json').data['estado'], 'CONFIRMADO')
        self.assertEqual(Charge.objects.get().status, 'confirmed')
        query.assert_called_once_with('external')

    @override_settings(PAYMENTS_ENABLED=False)
    @patch.object(Up4PayGateway, 'initiate_payment')
    def test_global_switch_blocks_network(self, initiate):
        self.assertEqual(self.client.post(self.url, self.data, format='json').status_code, 400)
        initiate.assert_not_called()

    @patch.object(Up4PayGateway, 'initiate_payment', return_value=GatewayResult('pending'))
    def test_pending_charge_without_provider_reference_can_be_retrieved_by_replay(self, initiate):
        self.assertEqual(self.client.post(self.url, self.data, format='json').status_code, 201)
        charge = Charge.objects.get()
        self.assertIsNotNone(charge.dispatched_at)
        self.assertEqual(self.client.post(self.url + str(charge.pk) + '/consultar/', {}, format='json').status_code, 400)
        self.assertEqual(self.client.post(self.url, self.data, format='json').status_code, 200)
        self.assertEqual(initiate.call_count, 1)

    @override_settings(UP4PAY_BEARER_TOKEN='', UP4PAY_PUBLIC_KEY='', UP4PAY_SECRET_KEY='')
    def test_missing_gateway_credentials_returns_503(self):
        self.assertEqual(self.client.post(self.url, self.data, format='json').status_code, 503)
        self.assertFalse(Charge.objects.exists())

    @patch('up4pay.gateways.up4pay.requests.request')
    def test_up4pay_payload_round_trip_preserves_metadata_and_distinct_references(self, send):
        send.return_value = Mock(status_code=201)
        send.return_value.json.return_value = {
            'referencia': 'UP4-987', 'estado': 'CONFIRMADO',
            'referencia_do_provedor': 'MPESA-transaction-99', 'estado_texto': 'Pago.',
        }
        result = self.client.post(self.url, self.data, format='json')
        self.assertEqual(result.status_code, 201, result.data)
        payload = send.call_args.kwargs['json']
        self.assertEqual(set(payload), {'msisdn', 'valor', 'idempotency_key', 'canal', 'referencia', 'descricao', 'metadata'})
        self.assertEqual(payload['metadata'], self.data['metadata'])
        self.assertEqual(payload['referencia'], self.data['referencia'])
        self.assertEqual(payload['descricao'], self.data['descricao'])
        self.assertEqual(payload['canal'], 'EMOLA')
        self.assertEqual(payload['msisdn'], '860000001')
        self.assertEqual(result.data['estado'], 'CONFIRMADO')
        self.assertEqual(result.data['referencia_up4pay'], 'UP4-987')
        self.assertEqual(result.data['referencia_do_provedor'], 'MPESA-transaction-99')
        self.assertEqual(result.data['idempotency_key'], self.data['idempotency_key'])
        self.assertIsNotNone(result.data['confirmado_em'])
        self.assertNotIn('amount', result.data)
        self.assertNotIn('status', result.data)

    @patch.object(Up4PayGateway, 'initiate_payment', return_value=GatewayResult('pending', 'external', provider_state='CRIADO'))
    def test_optional_channel_and_reference_and_filtered_listing(self, initiate):
        payload = {'msisdn': '840000001', 'valor': '12.34', 'idempotency_key': 'free-form-key'}
        first = self.client.post(self.url, payload, format='json')
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(first.data['canal'], 'MPESA')
        self.assertEqual(first.data['estado'], 'CRIADO')
        self.assertEqual(first.data['referencia_do_cliente'], '')
        second = self.client.post(self.url, {**payload, 'idempotency_key': 'another-free-form-key'}, format='json')
        self.assertEqual(second.status_code, 201, second.data)
        listing = self.client.get(self.url, {'estado': 'CRIADO', 'limite': 1})
        self.assertEqual(listing.data['total'], 2)
        self.assertEqual(len(listing.data['resultados']), 1)
        self.assertEqual(self.client.get(self.url, {'limite': -1}).status_code, 400)

    @patch.object(Up4PayGateway, 'initiate_payment', return_value=GatewayResult('pending', 'external'))
    def test_metadata_cannot_change_under_same_idempotency_key(self, initiate):
        self.client.post(self.url, self.data, format='json')
        altered = {**self.data, 'metadata': {'order': 999}}
        self.assertEqual(self.client.post(self.url, altered, format='json').status_code, 400)
        self.assertEqual(initiate.call_count, 1)

    def test_old_english_payload_is_not_silently_accepted(self):
        response = self.client.post(self.url, {'request_id': str(uuid.uuid4()), 'amount': '50',
                     'payer_phone': '840000001', 'method': 'mpesa'}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Charge.objects.exists())
