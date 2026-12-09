from django.urls import path
from .views import ChargesView, ChargeDetailView, ChargeRefreshView, LegacyChargesView, LegacyChargeDetailView, LegacyChargeRefreshView

app_name = 'payments'
urlpatterns = [
    path('cobrancas/', ChargesView.as_view(), name='cobrancas'),
    path('cobrancas/<uuid:referencia>/', ChargeDetailView.as_view(), name='cobranca'),
    path('cobrancas/<uuid:referencia>/consultar/', ChargeRefreshView.as_view(), name='cobranca-consultar'),
    # URL aliases only; all requests and responses use the Up4Pay contract.
    path('charges/', LegacyChargesView.as_view(), name='charges'),
    path('charges/<uuid:charge_id>/', LegacyChargeDetailView.as_view(), name='charge'),
    path('charges/<uuid:charge_id>/refresh/', LegacyChargeRefreshView.as_view(), name='charge-refresh'),
]
