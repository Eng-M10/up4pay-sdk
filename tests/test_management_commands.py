from io import StringIO

from django.contrib.auth.hashers import check_password
from django.core.management import call_command, CommandError
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from up4pay.models import PaymentApplication


class PaymentApplicationCommandTests(TestCase):
    def test_key_is_hashed_and_rotation_revokes_previous_secret(self):
        output = StringIO()
        call_command('create_payment_application', 'remote-app', stdout=output)
        header = output.getvalue().strip()
        secret = header.split('.', 1)[1]
        app = PaymentApplication.objects.get(pk='remote-app')
        self.assertNotEqual(app.api_key_hash, secret)
        self.assertTrue(check_password(secret, app.api_key_hash))
        output = StringIO()
        call_command('create_payment_application', 'remote-app', rotate=True, stdout=output)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=header)
        self.assertEqual(client.get('/api/v1/payments/charges/').status_code, 401)
        client.credentials(HTTP_AUTHORIZATION=output.getvalue().strip())
        self.assertEqual(client.get('/api/v1/payments/charges/').status_code, 200)

    @override_settings(UP4PAY_RESERVED_APPLICATION_CODES=('internal-billing',))
    def test_configured_reserved_code_cannot_be_created_or_rotated(self):
        with self.assertRaises(CommandError):
            call_command('create_payment_application', 'internal-billing', stdout=StringIO())
        self.assertFalse(PaymentApplication.objects.filter(pk='internal-billing').exists())
        app = PaymentApplication.objects.create(code='internal-billing', name='Internal billing')
        with self.assertRaises(CommandError):
            call_command('create_payment_application', app.pk, rotate=True, stdout=StringIO())
        app.refresh_from_db()
        self.assertFalse(app.api_key_hash)
