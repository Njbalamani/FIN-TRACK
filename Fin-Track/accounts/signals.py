from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import FinancialProfile, User


@receiver(post_save, sender=User)
def create_financial_profile(sender, instance, created, **kwargs):
    if created:
        FinancialProfile.objects.get_or_create(user=instance)
