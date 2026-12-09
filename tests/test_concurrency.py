import uuid
from unittest import skipUnless
from unittest.mock import patch
from django.db import connection
from django.test import TransactionTestCase, override_settings
from up4pay.contracts import GatewayResult
from up4pay.gateways.up4pay import Up4PayGateway
from up4pay.models import Charge, PaymentApplication
from up4pay.services import create_charge


@skipUnless(connection.vendor == 'postgresql', 'Concurrent row locks require PostgreSQL.')
@override_settings(PAYMENTS_ENABLED=True, UP4PAY_BEARER_TOKEN='up4_pk_test:sk_test-only')
class ConcurrentChargeTests(TransactionTestCase):
    @patch.object(Up4PayGateway, 'initiate_payment', return_value=GatewayResult('pending', 'one-debit'))
    def test_concurrent_retries_dispatch_only_once(self, initiate):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import close_old_connections, connections
        PaymentApplication.objects.create(code='concurrent', name='Concurrent')
        request_id = uuid.uuid4()
        barrier = Barrier(2)

        def charge():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return create_charge(application='concurrent', idempotency_key=str(request_id), referencia='same-order',
                                     valor='500', canal='MPESA', msisdn='258840000001').pk
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: charge(), range(2)))
        self.assertEqual(results[0], results[1])
        self.assertEqual(Charge.objects.count(), 1)
        self.assertEqual(initiate.call_count, 1)
