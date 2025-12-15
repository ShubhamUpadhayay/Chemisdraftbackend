# chemisdraft_core/permissions.py

from rest_framework.permissions import BasePermission
from .models import CompanyMember

class IsSuperAdmin(BasePermission):
    """Only Django superusers (SuperAdmin)"""
    
    def has_permission(self, request, view):
        return request.user and request.user.is_superuser
    
    message = "Only SuperAdmins can perform this action."


class IsCompanyAdmin(BasePermission):
    """Company admin or SuperAdmin"""
    
    def has_permission(self, request, view):
        if request.user.is_superuser:
            return True
        
        try:
            return request.user.companymember.role == 'admin'
        except (AttributeError, CompanyMember.DoesNotExist):
            return False
    
    message = "Only Company Admins can perform this action."


class IsCompanyMember(BasePermission):
    """Member of any company (includes admins)"""
    
    def has_permission(self, request, view):
        if request.user.is_superuser:
            return True
        
        return hasattr(request.user, 'companymember')
    
    message = "You must be a company member to access this resource."


class IsOwnerOrCompanyAdmin(BasePermission):
    """Owner of object or company admin"""
    
    def has_object_permission(self, request, view, obj):
        if request.user.is_superuser:
            return True
        
        # Check if user owns the object
        if hasattr(obj, 'user') and obj.user == request.user:
            return True
        
        # Check if user is company admin of same company
        try:
            member = request.user.companymember
            if member.role == 'admin':
                if hasattr(obj, 'company') and obj.company == member.company:
                    return True
                if hasattr(obj, 'user') and hasattr(obj.user, 'companymember'):
                    return obj.user.companymember.company == member.company
        except (AttributeError, CompanyMember.DoesNotExist):
            pass
        
        return False