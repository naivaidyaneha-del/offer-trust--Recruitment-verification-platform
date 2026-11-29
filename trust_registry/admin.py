"""Admin registrations for fraud cases, evidence, and appeals."""
from django.contrib import admin

from .models import Appeal, Evidence, FraudCase

admin.site.register(FraudCase)
admin.site.register(Evidence)
admin.site.register(Appeal)
