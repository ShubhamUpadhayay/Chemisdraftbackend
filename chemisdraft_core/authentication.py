# chemisdraft_core/authentication.py

from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework.exceptions import AuthenticationFailed
from .models import CompanyProfile, CompanyMember


class CompanyIDAuthenticationBackend(ModelBackend):
    """
    Custom authentication backend that requires:
    - Company ID (5 digits)
    - Username
    - Password
    
    Usage in login view:
        company_id = request.data.get('company_id')
        username = request.data.get('username')
        password = request.data.get('password')
        
        user = authenticate(
            request,
            company_id=company_id,
            username=username,
            password=password
        )
    """
    
    def authenticate(self, request, company_id=None, username=None, password=None, **kwargs):
        """
        Authenticate user with company_id, username, and password
        """
        
        # If no company_id provided, fall back to regular authentication
        if company_id is None:
            return super().authenticate(request, username=username, password=password, **kwargs)
        
        try:
            # Step 1: Validate company exists and is active
            try:
                company = CompanyProfile.objects.get(company_id=company_id, is_active=True)
            except CompanyProfile.DoesNotExist:
                return None  # Invalid company ID
            
            # Step 2: Get user by username
            try:
                user = User.objects.get(username=username)
            except User.DoesNotExist:
                return None  # Invalid username
            
            # Step 3: Check password
            if not user.check_password(password):
                return None  # Invalid password
            
            # Step 4: Check if user is active
            if not user.is_active:
                return None  # Inactive user
            
            # Step 5: Verify user belongs to the company
            # SuperAdmins can login without company check
            if user.is_superuser:
                return user
            
            try:
                member = CompanyMember.objects.get(user=user, company=company, is_active=True)
            except CompanyMember.DoesNotExist:
                return None  # User doesn't belong to this company
            
            # All checks passed
            return user
            
        except Exception as e:
            print(f"Authentication error: {e}")
            return None
    
    def get_user(self, user_id):
        """
        Get user by ID (required by Django authentication backend)
        """
        try:
            return User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return None


class CustomJWTAuthentication(JWTAuthentication):
    """
    Custom JWT authentication with enhanced error handling
    """
    
    def authenticate(self, request):
        try:
            return super().authenticate(request)
        except AuthenticationFailed as e:
            print(f"JWT Authentication failed: {e}")
            raise