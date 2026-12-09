"""Charge input in the Up4Pay public format."""
import json
from decimal import Decimal
from rest_framework import serializers
from .phone import normalize_phone
from ..models.charge import PAYMENT_CHANNEL_CHOICES


class ChargeInput(serializers.Serializer):
    msisdn = serializers.CharField(max_length=20)
    valor = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.01'))
    idempotency_key = serializers.CharField(max_length=128)
    canal = serializers.ChoiceField(choices=PAYMENT_CHANNEL_CHOICES, required=False, allow_blank=True, default='')
    referencia = serializers.CharField(max_length=80, required=False, allow_blank=True, default='')
    descricao = serializers.CharField(max_length=160, required=False, allow_blank=True, default='')
    metadata = serializers.DictField(required=False, default=dict)

    def to_internal_value(self, data):
        if isinstance(data, dict):
            unknown = set(data) - set(self.fields)
            if unknown:
                raise serializers.ValidationError({field: 'Campo não suportado; use o formato Up4Pay.' for field in sorted(unknown)})
        return super().to_internal_value(data)

    def validate_msisdn(self, value):
        try:
            return normalize_phone(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

    def validate_metadata(self, value):
        try:
            encoded = json.dumps(value, allow_nan=False)
        except (TypeError, ValueError):
            raise serializers.ValidationError('Metadata deve conter apenas valores JSON válidos.')
        if len(encoded) > 4096:
            raise serializers.ValidationError('Metadata acima de 4 KB.')
        return value

    def validate(self, attrs):
        channel = {'84': 'MPESA', '85': 'MPESA', '86': 'EMOLA', '87': 'EMOLA', '88': 'EMOLA'}.get(attrs['msisdn'][:2])
        if not channel:
            raise serializers.ValidationError({'msisdn': 'Este prefixo não corresponde a uma carteira suportada.'})
        if attrs['canal'] and attrs['canal'] != channel:
            raise serializers.ValidationError({'canal': 'O canal não corresponde ao prefixo do telefone.'})
        attrs['canal'] = channel
        return attrs
