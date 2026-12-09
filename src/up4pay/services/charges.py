"""Public Python operations accepting the Up4Pay charge payload."""
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from ..contracts.results import PROVIDER_STATUS
from ..gateways.up4pay import Up4PayGateway
from ..models import Charge, PaymentApplication
from ..validation.charges import ChargeInput
from ..signals import charge_updated


def reserve_charge(*, application, msisdn, valor, idempotency_key, canal='', referencia='',
                   descricao='', metadata=None, charge_id=None):
    """Persist the Up4Pay payload; the trusted consumer owns business consent."""
    data = ChargeInput(data={
        'msisdn': msisdn, 'valor': valor, 'idempotency_key': idempotency_key,
        'canal': canal, 'referencia': referencia, 'descricao': descricao,
        'metadata': metadata if metadata is not None else {},
    })
    data.is_valid(raise_exception=True)
    payload = data.validated_data
    values = {
        'idempotency_key': payload['idempotency_key'], 'reference': payload['referencia'],
        'amount': payload['valor'], 'currency': 'MZN', 'method': payload['canal'].lower(),
        'payer_phone': '258' + payload['msisdn'], 'description': payload['descricao'],
        'metadata': payload['metadata'],
    }
    with transaction.atomic():
        app = PaymentApplication.objects.select_for_update().get(pk=application)
        if not app.is_active:
            raise ValidationError('Aplicação de pagamentos desactivada.')
        previous = Charge.objects.filter(application=app, idempotency_key=values['idempotency_key']).first()
        if previous:
            if any(getattr(previous, field) != value for field, value in values.items()):
                raise ValidationError('Chave de idempotência utilizada com outros dados.')
            previous.created_now = False
            return previous
        if not settings.PAYMENTS_ENABLED:
            raise ValidationError('Cobranças desactivadas.')
        gateway = Up4PayGateway(values['method'])
        if values['reference'] and Charge.objects.filter(application=app, reference=values['reference'], status='pending').exists():
            raise ValidationError('Já existe uma cobrança pendente para esta referência.')
        charge = Charge.objects.create(application=app, gateway_url=gateway.base_url,
                                       provider_state='CRIADO', **({'id': charge_id} if charge_id else {}), **values)
        charge.created_now = True
        return charge


def apply_result(charge, result):
    if result.status not in Charge.Status.values:
        raise ValidationError('Desfecho de cobrança inválido.')
    with transaction.atomic():
        charge = Charge.objects.select_for_update().get(pk=charge.pk)
        if result.reference and charge.provider_reference and result.reference != charge.provider_reference:
            raise ValidationError('Referência divergente do gateway.')
        if charge.status not in {'failed', 'reversed'} and not (charge.status == 'confirmed' and result.status != 'reversed'):
            charge.status = result.status
            charge.detail = result.detail
            fallback = {'confirmed': 'CONFIRMADO', 'failed': 'FALHADO', 'reversed': 'REVERTIDO'}.get(result.status, 'AMBIGUO')
            compatible_state = (
                result.provider_state in Charge.PublicState.values
                and PROVIDER_STATUS.get(result.provider_state) == result.status
            )
            charge.provider_state = result.provider_state if compatible_state else fallback
            if result.reference:
                charge.provider_reference = result.reference
            if result.transaction_reference:
                charge.provider_transaction_reference = result.transaction_reference
            if result.status == 'confirmed' and not charge.confirmed_at:
                charge.confirmed_at = timezone.now()
            charge.save(update_fields=['status', 'detail', 'provider_reference', 'provider_state',
                                       'provider_transaction_reference', 'confirmed_at', 'updated_at'])
        charge_id = charge.pk
        transaction.on_commit(
            lambda: charge_updated.send_robust(sender=Charge, charge_id=charge_id),
            robust=True,
        )
    return charge


def execute_charge(charge):
    """Send at most once, with persisted application-scoped idempotency."""
    with transaction.atomic():
        charge = Charge.objects.select_for_update().get(pk=charge.pk)
        app = PaymentApplication.objects.get(pk=charge.application_id)
        if charge.dispatched_at or charge.status != 'pending':
            return charge
        if not settings.PAYMENTS_ENABLED or not app.is_active:
            raise ValidationError('Cobranças desactivadas.')
        gateway = Up4PayGateway(charge.method, base_url=charge.gateway_url)
        charge.dispatched_at = timezone.now()
        charge.provider_state = 'AMBIGUO'
        charge.save(update_fields=['dispatched_at', 'provider_state', 'updated_at'])
    result = gateway.initiate_payment(
        charge.reference, charge.amount, charge.payer_phone, charge.description,
        idempotency_key=f'lineup-{charge.pk}', metadata=charge.metadata,
    )
    return apply_result(charge, result)


def create_charge(**kwargs):
    """Charge using msisdn, valor, idempotency_key and optional Up4Pay fields."""
    reserved = reserve_charge(**kwargs)
    charge = execute_charge(reserved)
    charge.created_now = reserved.created_now
    return charge


def refresh_charge(charge):
    charge.refresh_from_db()
    if not charge.provider_reference:
        raise ValidationError('Cobrança sem referência externa; reconciliar com suporte antes de repetir.')
    gateway = Up4PayGateway(charge.method, base_url=charge.gateway_url)
    return apply_result(charge, gateway.query_payment(charge.provider_reference))


def reconcile_payments(*, application=None, limit=100):
    """Yield refreshed pending charges that have an Up4Pay reference."""
    charges = Charge.objects.filter(status='pending').exclude(provider_reference='').order_by('created_at')
    if application:
        charges = charges.filter(application_id=application)
    for charge in charges[:max(0, min(limit, 1000))]:
        yield refresh_charge(charge)


def get_charge(*, application, charge_id):
    return Charge.objects.get(application_id=application, pk=charge_id)
