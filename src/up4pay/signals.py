from django.dispatch import Signal

# Receivers must be idempotent. Consumers own fulfilment, subscriptions, etc.
charge_updated = Signal()
