from django.contrib import admin
from .models import Charge, PaymentApplication


@admin.register(PaymentApplication)
class ApplicationAdmin(admin.ModelAdmin):
    list_display = ['code', 'name', 'is_active']
    readonly_fields = ['api_key_hash']


@admin.register(Charge)
class ChargeAdmin(admin.ModelAdmin):
    list_display = ['id', 'application', 'reference', 'amount', 'currency', 'status', 'created_at']
    list_filter = ['application', 'status', 'method']
    search_fields = ['reference', 'provider_reference']
    readonly_fields = [field.name for field in Charge._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
