from django.core.exceptions import ImproperlyConfigured
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .authentication import ApplicationKeyAuthentication
from ..models import Charge
from .serializers import ChargeInput, ChargeSerializer, ChargeListSerializer, ChargeFilters
from ..services import create_charge, refresh_charge


class PaymentAPIView(APIView):
    authentication_classes = [ApplicationKeyAuthentication]
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'payment_api'


class ChargesView(PaymentAPIView):
    @extend_schema(operation_id='payments_cobrancas_list', responses=ChargeListSerializer, parameters=[ChargeFilters])
    def get(self, request):
        filters = ChargeFilters(data=request.query_params)
        filters.is_valid(raise_exception=True)
        values = filters.validated_data
        items = Charge.objects.filter(application=request.auth)
        if 'referencia_do_cliente' in values:
            items = items.filter(reference=values['referencia_do_cliente'])
        if 'estado' in values:
            items = items.filter(provider_state=values['estado'])
        if 'desde' in values:
            items = items.filter(created_at__date__gte=values['desde'])
        return Response({'total': items.count(), 'resultados': ChargeSerializer(items[:values['limite']], many=True).data})

    @extend_schema(operation_id='payments_cobrancas_create', request=ChargeInput, responses={201: ChargeSerializer, 200: ChargeSerializer})
    def post(self, request):
        data = ChargeInput(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            charge = create_charge(application=request.auth.pk, **data.validated_data)
        except ImproperlyConfigured:
            return Response({'detail': 'Gateway de pagamentos indisponível.'}, status=503)
        return Response(ChargeSerializer(charge).data, status=201 if charge.created_now else 200)


class ChargeDetailView(PaymentAPIView):
    def charge(self, request, referencia=None, charge_id=None):
        return get_object_or_404(Charge, application=request.auth, pk=referencia or charge_id)

    @extend_schema(operation_id='payments_cobranca_retrieve', responses=ChargeSerializer)
    def get(self, request, referencia=None, charge_id=None):
        charge = self.charge(request, referencia, charge_id)
        try:
            if charge.status == 'pending' and charge.provider_reference:
                charge = refresh_charge(charge)
        except ImproperlyConfigured:
            return Response({'detail': 'Gateway de pagamentos indisponível.'}, status=503)
        return Response(ChargeSerializer(charge).data)


class ChargeRefreshView(ChargeDetailView):
    http_method_names = ['post', 'options']

    @extend_schema(operation_id='payments_cobranca_consultar', request=None, responses=ChargeSerializer)
    def post(self, request, referencia=None, charge_id=None):
        try:
            charge = refresh_charge(self.charge(request, referencia, charge_id))
        except ImproperlyConfigured:
            return Response({'detail': 'Gateway de pagamentos indisponível.'}, status=503)
        return Response(ChargeSerializer(charge).data)


@extend_schema(exclude=True)
class LegacyChargesView(ChargesView):
    """Deprecated URL alias; only the canonical contract is documented."""


@extend_schema(exclude=True)
class LegacyChargeDetailView(ChargeDetailView):
    pass


@extend_schema(exclude=True)
class LegacyChargeRefreshView(ChargeRefreshView):
    pass
