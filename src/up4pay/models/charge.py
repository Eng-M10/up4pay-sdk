import uuid
from django.db import models
from .application import PaymentApplication


class Charge(models.Model):
    class PublicState(models.TextChoices):
        CRIADO = 'CRIADO', 'Criado'
        PENDENTE = 'PENDENTE', 'Pendente'
        AMBIGUO = 'AMBIGUO', 'Por esclarecer'
        CONFIRMADO = 'CONFIRMADO', 'Confirmado'
        FALHADO = 'FALHADO', 'Falhado'
        EXPIRADO = 'EXPIRADO', 'Expirado'
        REVERTIDO = 'REVERTIDO', 'Revertido'

    class Method(models.TextChoices):
        MPESA = 'mpesa', 'M-Pesa'
        EMOLA = 'emola', 'e-Mola'
        MKESH = 'mkesh', 'M-kesh'

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pendente'
        CONFIRMED = 'confirmed', 'Confirmado'
        FAILED = 'failed', 'Falhado'
        REVERSED = 'reversed', 'Revertido'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    application = models.ForeignKey(PaymentApplication, on_delete=models.PROTECT, related_name='charges')
    request_id = models.UUIDField(default=uuid.uuid4)
    idempotency_key = models.CharField(max_length=128, blank=True, default='')
    reference = models.CharField(max_length=150)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default='MZN')
    method = models.CharField(max_length=10, choices=Method.choices)
    payer_phone = models.CharField(max_length=12)
    description = models.CharField(max_length=200, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    gateway_url = models.URLField()
    provider_reference = models.CharField(max_length=150, blank=True)
    provider_transaction_reference = models.CharField(max_length=150, blank=True)
    provider_state = models.CharField(max_length=20, choices=PublicState.choices, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    detail = models.CharField(max_length=300, blank=True)
    dispatched_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(fields=['application', 'request_id'], name='payment_app_request_unique'),
            models.UniqueConstraint(fields=['application', 'idempotency_key'], condition=~models.Q(idempotency_key=''), name='payment_app_idempotency_unique'),
            models.UniqueConstraint(fields=['application', 'reference'], condition=models.Q(status='pending') & ~models.Q(reference=''), name='payment_pending_reference_unique'),
            models.CheckConstraint(check=models.Q(amount__gt=0), name='payment_charge_positive'),
        ]

    def __str__(self):
        return f'{self.application_id}: {self.reference} ({self.status})'

    @property
    def public_state(self):
        return self.provider_state or {'confirmed': 'CONFIRMADO', 'failed': 'FALHADO', 'reversed': 'REVERTIDO'}.get(self.status, 'PENDENTE')

    @property
    def public_channel(self):
        return self.method.upper()


# Importable paths for schema generators (without resolving nested classes).
PAYMENT_STATUS_CHOICES = Charge.Status.choices
PAYMENT_METHOD_CHOICES = Charge.Method.choices
PAYMENT_CHANNEL_CHOICES = [(value.upper(), label) for value, label in Charge.Method.choices]
PAYMENT_PROVIDER_STATE_CHOICES = Charge.PublicState.choices
