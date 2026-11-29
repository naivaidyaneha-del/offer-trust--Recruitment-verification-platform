"""Admin registrations for verification models."""
from django.contrib import admin

from .models import Offer, OfferDocument, OfferPassport, VerificationEvent

admin.site.register(Offer)
admin.site.register(OfferDocument)
admin.site.register(VerificationEvent)
admin.site.register(OfferPassport)
