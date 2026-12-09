from django.test import SimpleTestCase
from up4pay.models import Charge
from up4pay.services import get_charge_clarification


class ChargeClarificationTests(SimpleTestCase):
    def test_pending_states_never_assert_that_no_debit_occurred(self):
        for state in ['CRIADO', 'PENDENTE', 'AMBIGUO']:
            with self.subTest(state=state):
                charge = Charge(status='pending', provider_state=state, provider_reference='UP4-ref')
                result = get_charge_clarification(charge)
                self.assertEqual(result['estado'], state)
                self.assertIn(result['debito'], ['possivel', 'nao_confirmado'])
                self.assertTrue(result['pode_consultar'])
                self.assertIn('carteira', result['mensagem'])
                self.assertNotIn('não foi debitada', result['mensagem'])

    def test_ambiguous_without_reference_explains_possible_debit_and_support(self):
        result = get_charge_clarification(Charge(status='pending', provider_state='AMBIGUO'))
        self.assertEqual(result['debito'], 'possivel')
        self.assertIn('pode ter sido debitada', result['mensagem'])
        self.assertFalse(result['pode_consultar'])
        self.assertIn('Não efectue um novo pagamento', result['orientacao'])
        self.assertIn('suporte', result['orientacao'])
        self.assertEqual(get_charge_clarification(None)['debito'], 'possivel')

    def test_confirmed_reversed_and_failed_are_distinct(self):
        for state, status, debit in [('CONFIRMADO', 'confirmed', 'confirmado'),
                                     ('REVERTIDO', 'reversed', 'revertido'),
                                     ('FALHADO', 'failed', 'nao_confirmado'),
                                     ('EXPIRADO', 'failed', 'nao_confirmado')]:
            with self.subTest(state=state):
                result = get_charge_clarification(Charge(status=status, provider_state=state))
                self.assertEqual(result['estado'], state)
                self.assertEqual(result['debito'], debit)
