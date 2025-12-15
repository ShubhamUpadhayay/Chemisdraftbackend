
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from django.contrib.auth.models import User
from .models import CompanyProfile, CompanyMember

# ============================================================================
# CRITICAL FIX: Auto-manage is_staff based on role
# ============================================================================

@receiver(pre_save, sender=CompanyMember)
def manage_staff_status(sender, instance, **kwargs):
    """
    Automatically manage is_staff status when role changes
    
    - If role = 'admin' → set user.is_staff = True (can access /company-admin/)
    - If role = 'member' → set user.is_staff = False (API access only)
    - SuperAdmins (is_superuser=True) always keep is_staff=True
    """
    
    # Don't modify superusers
    if instance.user.is_superuser:
        return
    
    # Set is_staff based on role
    if instance.role == 'admin':
        # Company admin needs is_staff=True to access Django admin
        instance.user.is_staff = True
    else:
        # Regular members should not have admin access
        instance.user.is_staff = False
    
    instance.user.save()


@receiver(post_save, sender=User)
def ensure_superuser_has_no_company(sender, instance, created, **kwargs):
    """Ensure superusers don't get company memberships"""
    if instance.is_superuser and hasattr(instance, 'companymember'):
        instance.companymember.delete()