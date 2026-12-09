from django.db import models


class PaymentApplication(models.Model):
    """One consumer/backend. API secrets are stored as hashes only."""
    code = models.SlugField(primary_key=True, max_length=60)
    name = models.CharField(max_length=120)
    is_active = models.BooleanField(default=True)
    api_key_hash = models.CharField(max_length=256, blank=True, editable=False)

    @property
    def is_authenticated(self):
        return True

    def __str__(self):
        return self.name
