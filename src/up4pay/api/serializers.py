"""HTTP contracts use the Up4Pay field names and state vocabulary."""
from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field
from ..models import Charge
from ..models.charge import PAYMENT_CHANNEL_CHOICES
from ..validation.charges import ChargeInput
from ..services.clarifications import get_charge_clarification

__all__ = ['ChargeInput', 'ChargeSerializer', 'ChargeListSerializer', 'ChargeFilters']


class ChargeClarificationSerializer(serializers.Serializer):
    estado = serializers.ChoiceField(choices=Charge.PublicState.choices, read_only=True)
    titulo = serializers.CharField(read_only=True)
    mensagem = serializers.CharField(read_only=True)
    orientacao = serializers.CharField(read_only=True)
    debito = serializers.ChoiceField(choices=['confirmado', 'possivel', 'nao_confirmado', 'revertido'], read_only=True)
    pode_consultar = serializers.BooleanField(read_only=True)
    atualizado_em = serializers.DateTimeField(read_only=True, allow_null=True)


class ChargeSerializer(serializers.ModelSerializer):
    esclarecimento = serializers.SerializerMethodField()
    referencia = serializers.UUIDField(source='id', read_only=True)
    referencia_do_cliente = serializers.CharField(source='reference', read_only=True)
    referencia_up4pay = serializers.CharField(source='provider_reference', read_only=True)
    referencia_do_provedor = serializers.CharField(source='provider_transaction_reference', read_only=True)
    msisdn = serializers.SerializerMethodField()
    valor = serializers.DecimalField(source='amount', max_digits=12, decimal_places=2, read_only=True)
    moeda = serializers.CharField(source='currency', read_only=True)
    canal = serializers.ChoiceField(source='public_channel', choices=PAYMENT_CHANNEL_CHOICES, read_only=True)
    estado = serializers.ChoiceField(source='public_state', choices=Charge.PublicState.choices, read_only=True)
    estado_texto = serializers.SerializerMethodField()
    descricao = serializers.CharField(source='description', read_only=True)
    confirmado_em = serializers.DateTimeField(source='confirmed_at', read_only=True)
    pede_atencao = serializers.SerializerMethodField()

    class Meta:
        model = Charge
        fields = ['referencia', 'referencia_do_cliente', 'referencia_up4pay', 'idempotency_key',
                  'estado', 'estado_texto', 'canal', 'msisdn', 'valor', 'moeda', 'descricao',
                  'referencia_do_provedor', 'metadata', 'pede_atencao', 'created_at', 'confirmado_em', 'esclarecimento']
        read_only_fields = fields

    def get_msisdn(self, obj) -> str:
        return obj.payer_phone.removeprefix('258')

    def get_estado_texto(self, obj) -> str:
        return obj.detail or {
            'CRIADO': 'Registada. Ainda não enviada ao provedor.',
            'PENDENTE': 'À espera de confirmação.', 'AMBIGUO': 'Confirmação por obter; pode ter havido débito.',
            'CONFIRMADO': 'Pago.', 'FALHADO': 'Pagamento falhado.',
            'EXPIRADO': 'O cliente não confirmou a tempo.', 'REVERTIDO': 'Devolvido ao cliente.',
        }.get(obj.public_state, 'Estado por confirmar.')

    def get_pede_atencao(self, obj) -> bool:
        return obj.public_state == 'AMBIGUO'

    @extend_schema_field(ChargeClarificationSerializer)
    def get_esclarecimento(self, obj):
        return ChargeClarificationSerializer(get_charge_clarification(obj)).data


class ChargeListSerializer(serializers.Serializer):
    total = serializers.IntegerField(read_only=True)
    resultados = ChargeSerializer(many=True, read_only=True)


class ChargeFilters(serializers.Serializer):
    estado = serializers.ChoiceField(choices=Charge.PublicState.choices, required=False)
    desde = serializers.DateField(required=False)
    limite = serializers.IntegerField(min_value=1, max_value=200, default=50)
    referencia_do_cliente = serializers.CharField(max_length=80, required=False)
