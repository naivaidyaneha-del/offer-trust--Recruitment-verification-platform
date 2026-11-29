"""Admin registrations for compensation vault models."""
from django.contrib import admin

from .models import CompensationRecord, ConsentGrant

admin.site.register(CompensationRecord)
admin.site.register(ConsentGrant)
