import uuid
from decimal import Decimal
from unittest.mock import patch
from django.db import transaction
from django.test import TestCase, override_settings
from up4pay.contracts import GatewayResult
from up4pay.gateways.up4pay import Up4PayGateway
from up4pay.models import Charge, PaymentApplication
from up4pay.services import apply_result, create_charge, execute_charge, reconcile_payments, reserve_charge


@override_settings(PAYMENTS_ENABLED=True, UP4PAY_BEARER_TOKEN='up4_pk_test:sk_test-only')
class PaymentServiceTests(TestCase):
    def setUp(self):
        PaymentApplication.objects.create(code='internal', name='Internal')
        self.args = {'application': 'internal', 'idempotency_key': 'reservation-1-attempt-1', 'referencia': 'reservation-1',
                     'valor': Decimal('500.00'), 'canal': 'MPESA', 'msisdn': '258840000001'}

    @patch.object(Up4PayGateway, 'initiate_payment', return_value=GatewayResult('pending', 'external'))
    def test_reservation_separates_database_from_network_and_dispatches_once(self, initiate):
        charge = reserve_charge(**self.args)
        initiate.assert_not_called()
        execute_charge(charge)
        execute_charge(charge)
        self.assertEqual(initiate.call_count, 1)

    @patch('up4pay.services.charges.charge_updated.send_robust')
    def test_outcome_is_consistent_and_emitted_only_after_commit(self, send):
        charge = reserve_charge(**self.args)
        result = GatewayResult('confirmed', 'external', provider_state='PENDENTE')
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            with transaction.atomic():
                apply_result(charge, result)
                transaction.set_rollback(True)
        self.assertEqual(callbacks, [])
        charge.refresh_from_db()
        self.assertEqual(charge.status, 'pending')
        send.assert_not_called()

        with self.captureOnCommitCallbacks(execute=True):
            updated = apply_result(charge, result)
            self.assertEqual(updated.public_state, 'CONFIRMADO')
            send.assert_not_called()
        send.assert_called_once_with(sender=Charge, charge_id=charge.pk)

    @patch.object(Up4PayGateway, 'initiate_payment', return_value=GatewayResult('pending', 'external'))
    @patch.object(Up4PayGateway, 'query_payment', return_value=GatewayResult('confirmed', 'external'))
    def test_reconcile_payments_queries_only_referenced_charges_for_the_application(self, query, initiate):
        charge = create_charge(**self.args)
        reserve_charge(**{**self.args, 'idempotency_key': 'no-reference', 'referencia': 'other-order'})
        PaymentApplication.objects.create(code='other', name='Other')
        other = create_charge(**{**self.args, 'application': 'other'})

        updated = list(reconcile_payments(application='internal'))

        self.assertEqual([(item.pk, item.status) for item in updated], [(charge.pk, 'confirmed')])
        query.assert_called_once_with('external')
        other.refresh_from_db()
        self.assertEqual(other.status, 'pending')

    @patch.object(Up4PayGateway, 'initiate_payment', return_value=GatewayResult('confirmed', 'external'))
    def test_terminal_result_not_overwritten_but_reversal_recorded(self, initiate):
        from up4pay.services import apply_result
        charge = create_charge(**self.args)
        self.assertEqual(apply_result(charge, GatewayResult('pending', 'external')).status, 'confirmed')
        self.assertEqual(apply_result(charge, GatewayResult('reversed', 'external')).status, 'reversed')
        self.assertEqual(apply_result(charge, GatewayResult('confirmed', 'external')).status, 'reversed')

    @patch.object(Up4PayGateway, 'initiate_payment', return_value=GatewayResult('pending', 'external'))
    def test_divergent_reference_is_rejected(self, initiate):
        from rest_framework.exceptions import ValidationError
        from up4pay.services import apply_result
        charge = create_charge(**self.args)
        with self.assertRaises(ValidationError):
            apply_result(charge, GatewayResult('confirmed', 'different'))
        charge.refresh_from_db()
        self.assertEqual(charge.status, 'pending')

    @patch.object(Up4PayGateway, 'initiate_payment', return_value=GatewayResult('pending', 'external'))
    def test_retry_of_dispatched_charge_uses_saved_result_when_credentials_are_removed(self, initiate):
        original = create_charge(**self.args)
        with override_settings(UP4PAY_BEARER_TOKEN='', UP4PAY_PUBLIC_KEY='', UP4PAY_SECRET_KEY=''):
            repeated = create_charge(**self.args)
        self.assertEqual(repeated.pk, original.pk)
        self.assertEqual(initiate.call_count, 1)

    @patch.object(Up4PayGateway, 'initiate_payment')
    def test_legacy_payload_backfill_preserves_idempotency_without_redispatch(self, initiate):
        import importlib
        from types import SimpleNamespace
        from django.apps import apps
        from django.db import connection
        from django.utils import timezone
        legacy = Charge.objects.create(
            application_id='internal', request_id=uuid.uuid4(), reference='legacy-order',
            amount='500', method='mpesa', payer_phone='258840000001', description='Legacy',
            gateway_url='https://example.test/api/v1', status='confirmed',
            dispatched_at=timezone.now(), provider_reference='old-up4pay',
        )
        migration = importlib.import_module('up4pay.migrations.0002_up4pay_charge_contract')
        for _ in range(2):
            migration.backfill_up4pay_contract(apps, SimpleNamespace(connection=connection))
        result = create_charge(application='internal', msisdn='840000001', valor='500.00',
                               idempotency_key=str(legacy.request_id), canal='MPESA',
                               referencia='legacy-order', descricao='Legacy')
        self.assertEqual(result.pk, legacy.pk)
        self.assertEqual(result.public_state, 'CONFIRMADO')
        self.assertEqual(result.confirmed_at, legacy.updated_at)
        self.assertEqual(result.provider_reference, 'old-up4pay')
        initiate.assert_not_called()
