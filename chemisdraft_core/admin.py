# chemisdraft_core/admin.py - COMPLETE WITH PERMISSIONS

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User
from django.utils.html import format_html
from django.db.models import Sum
from django.urls import reverse, path
from django.shortcuts import render, redirect
from django.contrib import messages
from django.http import HttpResponseRedirect
from .models import (
    CompanyProfile, CompanyMember, CompanyTokenTransaction,
    MemberTokenTransaction, TokenUsageRecord, UploadedFile,
    MTORecord, QueryHistory, Project
)

# ============================================================================
# SUPERADMIN SITE (Default Django Admin)
# ============================================================================

admin.site.site_header = "ChemisDraft SuperAdmin Panel"
admin.site.site_title = "ChemisDraft Admin"
admin.site.index_title = "Welcome to ChemisDraft SuperAdmin Panel"


# ============================================================================
# COMPANY ADMIN SITE (Separate Admin for Company Admins)
# ============================================================================

class CompanyAdminSite(admin.AdminSite):
    """Separate admin site for company administrators"""
    
    site_header = "ChemisDraft Company Admin Panel"
    site_title = "Company Admin"
    index_title = "Manage Your Company"
    
    def has_permission(self, request):
        """
        Allow company admins to login to company-admin panel
        Requirements:
        1. User must be active
        2. User must be a company member
        3. User must have admin role
        4. User must have is_staff=True
        """
        if not request.user.is_active:
            return False
        
        try:
            member = request.user.companymember
            return member.role == 'admin' and member.is_active and request.user.is_staff
        except (AttributeError, CompanyMember.DoesNotExist):
            return False
    
    def index(self, request, extra_context=None):
        """Custom index page with company statistics"""
        extra_context = extra_context or {}
        
        try:
            member = request.user.companymember
            company = member.company
            
            # Get statistics
            total_members = company.members.filter(is_active=True).count()
            total_projects = Project.objects.filter(company=company, is_active=True).count()
            total_files = UploadedFile.objects.filter(company=company).count()
            total_allocated = company.members.aggregate(total=Sum('allocated_tokens'))['total'] or 0
            total_used = company.members.aggregate(total=Sum('used_tokens'))['total'] or 0
            
            extra_context.update({
                'company': company,
                'total_members': total_members,
                'max_members': company.max_members,
                'available_slots': company.max_members - total_members,
                'total_projects': total_projects,
                'total_files': total_files,
                'total_tokens': company.total_tokens,
                'total_credits': company.credits,
                'allocated_tokens': total_allocated,
                'allocated_credits': total_allocated / 10000,
                'used_tokens': total_used,
                'used_credits': total_used / 10000,
                'remaining_tokens': company.total_tokens - total_allocated,
                'remaining_credits': (company.total_tokens - total_allocated) / 10000,
            })
        except:
            pass
        
        return super().index(request, extra_context)


# Create company admin site instance
company_admin_site = CompanyAdminSite(name='company_admin')


# ============================================================================
# HELPER MIXIN FOR PERMISSIONS
# ============================================================================

class CompanyAdminPermissionMixin:
    """Mixin to add standard permissions for company admin"""
    
    def _is_company_admin(self, request):
        """Check if user is company admin"""
        try:
            member = request.user.companymember
            return member.role == 'admin' and member.is_active
        except (AttributeError, CompanyMember.DoesNotExist):
            return False
    
    def _get_company(self, request):
        """Get admin's company"""
        try:
            return request.user.companymember.company
        except (AttributeError, CompanyMember.DoesNotExist):
            return None
    
    def has_module_permission(self, request):
        """Can see this module in admin menu"""
        return self._is_company_admin(request)
    
    def has_view_permission(self, request, obj=None):
        """Can view objects"""
        if not self._is_company_admin(request):
            return False
        
        if obj is None:
            return True
        
        # Check if object belongs to admin's company
        company = self._get_company(request)
        if hasattr(obj, 'company'):
            return obj.company == company
        
        return True
    
    def has_change_permission(self, request, obj=None):
        """Can edit objects"""
        if not self._is_company_admin(request):
            return False
        
        if obj is None:
            return True
        
        # Check if object belongs to admin's company
        company = self._get_company(request)
        if hasattr(obj, 'company'):
            return obj.company == company
        
        return True
    
    def has_add_permission(self, request):
        """Can add new objects - DISABLED for most models"""
        return False  # Override in specific admin classes if needed
    
    def has_delete_permission(self, request, obj=None):
        """Can delete objects - DISABLED"""
        return False  # Override in specific admin classes if needed


# ============================================================================
# SUPERADMIN - COMPANY MANAGEMENT
# ============================================================================

@admin.register(CompanyProfile)
class CompanyProfileAdmin(admin.ModelAdmin):
    list_display = [
        'company_id', 'company_name', 'get_admin', 'get_credits', 
        'get_remaining_credits', 'get_member_count', 'max_members', 
        'is_active', 'created_at'
    ]
    list_filter = ['is_active', 'created_at']
    search_fields = ['company_name', 'company_id']
    readonly_fields = [
        'id', 'company_id', 'created_at', 'updated_at', 'get_credits', 
        'get_remaining_credits', 'get_allocated_credits', 'get_member_count',
        'current_member_count'
    ]
    
    fieldsets = (
        ('Company Information', {
            'fields': ('id', 'company_id', 'company_name', 'created_by', 'is_active', 'max_members')
        }),
        ('Token Management', {
            'fields': (
                'total_tokens', 'used_tokens', 'get_credits',
                'get_allocated_credits', 'get_remaining_credits'
            )
        }),
        ('Members', {
            'fields': ('current_member_count', 'get_member_count')
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at')
        }),
    )
    
    actions = ['allocate_tokens', 'activate_companies', 'deactivate_companies']
    
    def get_admin(self, obj):
        admin = obj.get_admin()
        return admin.user.username if admin else 'No Admin'
    get_admin.short_description = 'Admin'
    
    def get_credits(self, obj):
        return f"{obj.credits:,} credits"
    get_credits.short_description = 'Total Credits'
    
    def get_remaining_credits(self, obj):
        return f"{obj.remaining_credits:,} credits"
    get_remaining_credits.short_description = 'Remaining Credits'
    
    def get_allocated_credits(self, obj):
        return f"{obj.allocated_tokens / 10000:,} credits"
    get_allocated_credits.short_description = 'Allocated Credits'
    
    def get_member_count(self, obj):
        return f"{obj.current_member_count}/{obj.max_members}"
    get_member_count.short_description = 'Members'
    
    def allocate_tokens(self, request, queryset):
        for company in queryset:
            company.add_tokens(100000, request.user)
        self.message_user(request, f"Allocated 10 credits to {queryset.count()} companies")
    allocate_tokens.short_description = "Allocate 10 credits to selected companies"
    
    def activate_companies(self, request, queryset):
        queryset.update(is_active=True)
        self.message_user(request, f"Activated {queryset.count()} companies")
    activate_companies.short_description = "Activate selected companies"
    
    def deactivate_companies(self, request, queryset):
        queryset.update(is_active=False)
        self.message_user(request, f"Deactivated {queryset.count()} companies")
    deactivate_companies.short_description = "Deactivate selected companies"


# ============================================================================
# SUPERADMIN - COMPANY MEMBER ADMIN
# ============================================================================

@admin.register(CompanyMember)
class CompanyMemberAdmin(admin.ModelAdmin):
    list_display = [
        'get_username', 'company', 'get_company_id', 'role', 'get_credits', 
        'get_remaining_credits', 'get_staff_status', 'is_active', 'joined_at'
    ]
    list_filter = ['role', 'is_active', 'company', 'joined_at']
    search_fields = ['user__username', 'user__email', 'company__company_name', 'company__company_id']
    readonly_fields = [
        'id', 'joined_at', 'updated_at', 'get_credits',
        'get_remaining_credits', 'get_used_credits'
    ]
    
    fieldsets = (
        ('Member Information', {
            'fields': ('id', 'user', 'company', 'role', 'is_active')
        }),
        ('Token Allocation', {
            'fields': (
                'allocated_tokens', 'used_tokens', 'get_credits',
                'get_remaining_credits', 'get_used_credits'
            )
        }),
        ('Timestamps', {
            'fields': ('joined_at', 'updated_at')
        }),
    )
    
    actions = ['make_admin', 'make_member', 'activate_members', 'deactivate_members']
    
    def get_username(self, obj):
        return obj.user.username
    get_username.short_description = 'Username'
    
    def get_company_id(self, obj):
        return obj.company.company_id
    get_company_id.short_description = 'Company ID'
    
    def get_staff_status(self, obj):
        if obj.user.is_staff:
            return format_html('<span style="color: green;">✅ Admin Access</span>')
        return format_html('<span style="color: red;">❌ No Admin</span>')
    get_staff_status.short_description = 'Admin Panel Access'
    
    def get_credits(self, obj):
        return f"{obj.credits:,} credits"
    get_credits.short_description = 'Allocated Credits'
    
    def get_remaining_credits(self, obj):
        return f"{obj.remaining_credits:,} credits"
    get_remaining_credits.short_description = 'Remaining Credits'
    
    def get_used_credits(self, obj):
        return f"{obj.used_credits:,} credits"
    get_used_credits.short_description = 'Used Credits'
    
    def make_admin(self, request, queryset):
        count = 0
        for member in queryset:
            if not member.user.is_superuser:
                member.role = 'admin'
                member.user.is_staff = True
                member.user.save()
                member.save()
                count += 1
        
        self.message_user(request, f"Changed {count} members to admin (with admin panel access enabled)")
    make_admin.short_description = "✅ Make selected members ADMIN (enables admin panel access)"
    
    def make_member(self, request, queryset):
        count = 0
        for member in queryset:
            if not member.user.is_superuser:
                member.role = 'member'
                member.user.is_staff = False
                member.user.save()
                member.save()
                count += 1
        
        self.message_user(request, f"Changed {count} admins to regular member (admin panel access disabled)")
    make_member.short_description = "❌ Make selected admins REGULAR MEMBERS (disables admin panel)"
    
    def activate_members(self, request, queryset):
        queryset.update(is_active=True)
        self.message_user(request, f"Activated {queryset.count()} members")
    activate_members.short_description = "Activate selected members"
    
    def deactivate_members(self, request, queryset):
        queryset.update(is_active=False)
        self.message_user(request, f"Deactivated {queryset.count()} members")
    deactivate_members.short_description = "Deactivate selected members"


# ============================================================================
# SUPERADMIN - TRANSACTION ADMINS
# ============================================================================

@admin.register(CompanyTokenTransaction)
class CompanyTokenTransactionAdmin(admin.ModelAdmin):
    list_display = [
        'company', 'get_company_id', 'transaction_type', 'get_credits_amount',
        'performed_by', 'created_at'
    ]
    list_filter = ['transaction_type', 'created_at']
    search_fields = ['company__company_name', 'company__company_id', 'description']
    readonly_fields = ['id', 'created_at', 'get_credits_amount']
    
    def get_company_id(self, obj):
        return obj.company.company_id
    get_company_id.short_description = 'Company ID'
    
    def get_credits_amount(self, obj):
        return f"{obj.credits_amount:+.2f} credits"
    get_credits_amount.short_description = 'Credits Amount'
    
    def has_add_permission(self, request):
        return False


@admin.register(MemberTokenTransaction)
class MemberTokenTransactionAdmin(admin.ModelAdmin):
    list_display = [
        'get_member', 'get_company', 'get_company_id', 'transaction_type',
        'get_credits_amount', 'performed_by', 'created_at'
    ]
    list_filter = ['transaction_type', 'created_at']
    search_fields = ['member__user__username', 'description']
    readonly_fields = ['id', 'created_at', 'get_credits_amount']
    
    def get_member(self, obj):
        return obj.member.user.username
    get_member.short_description = 'Member'
    
    def get_company(self, obj):
        return obj.member.company.company_name
    get_company.short_description = 'Company'
    
    def get_company_id(self, obj):
        return obj.member.company.company_id
    get_company_id.short_description = 'Company ID'
    
    def get_credits_amount(self, obj):
        return f"{obj.credits_amount:+.3f} credits"
    get_credits_amount.short_description = 'Credits Amount'
    
    def has_add_permission(self, request):
        return False


@admin.register(TokenUsageRecord)
class TokenUsageRecordAdmin(admin.ModelAdmin):
    list_display = [
        'get_member', 'get_company', 'get_project', 'operation_type',
        'get_credits_used', 'model_used', 'created_at'
    ]
    list_filter = ['operation_type', 'model_used', 'created_at']
    search_fields = ['member__user__username', 'member__company__company_name']
    readonly_fields = ['id', 'created_at', 'get_credits_used']
    
    def get_member(self, obj):
        return obj.member.user.username
    get_member.short_description = 'Member'
    
    def get_company(self, obj):
        return obj.member.company.company_name
    get_company.short_description = 'Company'
    
    def get_project(self, obj):
        return obj.project.project_name if obj.project else 'N/A'
    get_project.short_description = 'Project'
    
    def get_credits_used(self, obj):
        return f"{obj.credits_used:.3f} credits"
    get_credits_used.short_description = 'Credits Used'
    
    def has_add_permission(self, request):
        return False


# ============================================================================
# SUPERADMIN - PROJECT ADMIN
# ============================================================================

@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = [
        'project_name', 'get_username', 'company', 'get_company_id',
        'is_active', 'created_at'
    ]
    list_filter = ['is_active', 'company', 'created_at']
    search_fields = ['project_name', 'user__username', 'company__company_name', 'company__company_id']
    readonly_fields = ['id', 'created_at', 'updated_at']
    
    def get_username(self, obj):
        return obj.user.username
    get_username.short_description = 'Owner'
    
    def get_company_id(self, obj):
        return obj.company.company_id
    get_company_id.short_description = 'Company ID'
    
    def has_add_permission(self, request):
        return False


# ============================================================================
# SUPERADMIN - FILE & DATA ADMINS
# ============================================================================

@admin.register(UploadedFile)
class UploadedFileAdmin(admin.ModelAdmin):
    list_display = [
        'original_filename', 'get_username', 'company', 'get_project',
        'status', 'get_file_size_display', 'uploaded_at', 'is_expired'
    ]
    list_filter = ['status', 'company', 'uploaded_at']
    search_fields = ['original_filename', 'user__username', 'company__company_name']
    readonly_fields = ['id', 'uploaded_at', 'processed_at', 'get_file_size_display', 'is_expired']
    
    def get_username(self, obj):
        return obj.user.username
    get_username.short_description = 'User'
    
    def get_project(self, obj):
        return obj.project.project_name
    get_project.short_description = 'Project'
    
    def has_add_permission(self, request):
        return False


@admin.register(MTORecord)
class MTORecordAdmin(admin.ModelAdmin):
    list_display = [
        'get_filename', 'get_username', 'company', 'get_project',
        'extraction_type', 'get_total_items', 'created_at'
    ]
    list_filter = ['extraction_type', 'company', 'created_at']
    search_fields = ['uploaded_file__original_filename', 'user__username']
    readonly_fields = ['id', 'created_at', 'updated_at', 'get_total_items']
    
    def get_filename(self, obj):
        return obj.uploaded_file.original_filename
    get_filename.short_description = 'File'
    
    def get_username(self, obj):
        return obj.user.username
    get_username.short_description = 'User'
    
    def get_project(self, obj):
        return obj.project.project_name
    get_project.short_description = 'Project'
    
    def has_add_permission(self, request):
        return False


@admin.register(QueryHistory)
class QueryHistoryAdmin(admin.ModelAdmin):
    list_display = [
        'get_username', 'company', 'get_project', 'get_question_preview',
        'response_time', 'created_at'
    ]
    list_filter = ['company', 'created_at']
    search_fields = ['user__username', 'question', 'answer']
    readonly_fields = ['id', 'created_at']
    
    def get_username(self, obj):
        return obj.user.username
    get_username.short_description = 'User'
    
    def get_project(self, obj):
        return obj.project.project_name
    get_project.short_description = 'Project'
    
    def has_add_permission(self, request):
        return False


# ============================================================================
# SUPERADMIN - CUSTOM USER ADMIN
# ============================================================================

class CompanyMemberInline(admin.StackedInline):
    model = CompanyMember
    can_delete = False
    verbose_name_plural = 'Company Membership'
    readonly_fields = ['id', 'joined_at', 'company']
    extra = 0
    fields = ['company', 'role', 'allocated_tokens', 'used_tokens', 'is_active']


class CustomUserAdmin(BaseUserAdmin):
    inlines = (CompanyMemberInline,)
    list_display = ['username', 'email', 'get_company', 'get_company_id', 'get_role', 'is_active', 'is_superuser']
    list_filter = ['is_active', 'is_superuser', 'companymember__role']
    search_fields = ['username', 'email', 'companymember__company__company_name', 'companymember__company__company_id']
    
    def get_company(self, obj):
        if hasattr(obj, 'companymember'):
            return obj.companymember.company.company_name
        return 'No Company'
    get_company.short_description = 'Company'
    
    def get_company_id(self, obj):
        if hasattr(obj, 'companymember'):
            return obj.companymember.company.company_id
        return 'N/A'
    get_company_id.short_description = 'Company ID'
    
    def get_role(self, obj):
        if obj.is_superuser:
            return 'SuperAdmin'
        if hasattr(obj, 'companymember'):
            return obj.companymember.get_role_display()
        return 'No Role'
    get_role.short_description = 'Role'


admin.site.unregister(User)
admin.site.register(User, CustomUserAdmin)


# ============================================================================
# COMPANY ADMIN SITE - FILTERED VIEWS WITH FULL PERMISSIONS
# ============================================================================

class CompanyAdminMemberAdmin(CompanyAdminPermissionMixin, admin.ModelAdmin):
    """Company admin sees only their company's members - WITH PERMISSIONS"""
    
    list_display = [
        'get_username', 'get_email', 'role', 'get_allocated_credits',
        'get_remaining_credits', 'get_used_credits', 'is_active', 'joined_at'
    ]
    list_filter = ['role', 'is_active', 'joined_at']
    search_fields = ['user__username', 'user__email']
    readonly_fields = ['id', 'user', 'company', 'joined_at', 'updated_at', 'used_tokens']
    
    fieldsets = (
        ('Member Information', {
            'fields': ('id', 'user', 'company', 'role', 'is_active')
        }),
        ('Token Allocation', {
            'fields': ('allocated_tokens', 'used_tokens'),
            'description': 'Allocate tokens to this member. 10,000 tokens = 1 credit.'
        }),
        ('Timestamps', {
            'fields': ('joined_at', 'updated_at')
        }),
    )
    
    def get_queryset(self, request):
        """Filter to show only members of admin's company"""
        qs = super().get_queryset(request)
        if not request.user.is_superuser:
            try:
                admin_member = request.user.companymember
                return qs.filter(company=admin_member.company)
            except CompanyMember.DoesNotExist:
                return qs.none()
        return qs
    
    def get_username(self, obj):
        return obj.user.username
    get_username.short_description = 'Username'
    
    def get_email(self, obj):
        return obj.user.email
    get_email.short_description = 'Email'
    
    def get_allocated_credits(self, obj):
        return f"{obj.credits:,.1f}"
    get_allocated_credits.short_description = 'Allocated (Credits)'
    
    def get_remaining_credits(self, obj):
        return f"{obj.remaining_credits:,.1f}"
    get_remaining_credits.short_description = 'Remaining (Credits)'
    
    def get_used_credits(self, obj):
        return f"{obj.used_credits:,.1f}"
    get_used_credits.short_description = 'Used (Credits)'
    
    # CRITICAL: Override to allow editing tokens
    def has_change_permission(self, request, obj=None):
        """Allow editing member allocations"""
        if not self._is_company_admin(request):
            return False
        
        if obj is None:
            return True
        
        # Can edit members in same company
        company = self._get_company(request)
        return obj.company == company
    
    def has_add_permission(self, request):
        """Cannot add members via admin - only via API"""
        return False
    
    def has_delete_permission(self, request, obj=None):
        """Cannot delete members"""
        return False
    
    def save_model(self, request, obj, form, change):
        """Save with validation"""
        if change and 'allocated_tokens' in form.changed_data:
            # Validate token allocation
            old_allocation = CompanyMember.objects.get(pk=obj.pk).allocated_tokens
            new_allocation = obj.allocated_tokens
            diff = new_allocation - old_allocation
            
            if diff > 0:  # Increasing allocation
                company = obj.company
                allocated = company.members.exclude(pk=obj.pk).aggregate(
                    total=Sum('allocated_tokens')
                )['total'] or 0
                available = company.total_tokens - allocated
                
                if diff > available:
                    messages.error(
                        request,
                        f'Insufficient tokens. Available: {available / 10000:.1f} credits'
                    )
                    return
        
        super().save_model(request, obj, form, change)
        
        if change and 'allocated_tokens' in form.changed_data:
            # Record transaction
            MemberTokenTransaction.objects.create(
                member=obj,
                transaction_type='admin_allocation',
                tokens_amount=diff,
                description=f'Token allocation adjusted by {request.user.username}',
                performed_by=request.user,
                balance_before=old_allocation,
                balance_after=new_allocation
            )
            messages.success(request, f'Allocated {diff / 10000:.1f} credits to {obj.user.username}')


class CompanyAdminProjectAdmin(CompanyAdminPermissionMixin, admin.ModelAdmin):
    """Company admin sees all projects in their company - READ ONLY"""
    
    list_display = ['project_name', 'get_username', 'description', 'is_active', 'created_at']
    list_filter = ['is_active', 'created_at']
    search_fields = ['project_name', 'user__username', 'description']
    readonly_fields = ['id', 'user', 'company', 'created_at', 'updated_at']
    
    fieldsets = (
        ('Project Information', {
            'fields': ('id', 'project_name', 'description', 'user', 'company', 'is_active')
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at')
        }),
    )
    
    def get_queryset(self, request):
        """Filter to show only projects in admin's company"""
        qs = super().get_queryset(request)
        if not request.user.is_superuser:
            try:
                admin_member = request.user.companymember
                return qs.filter(company=admin_member.company)
            except CompanyMember.DoesNotExist:
                return qs.none()
        return qs
    
    def get_username(self, obj):
        return obj.user.username
    get_username.short_description = 'Owner'
    
    def has_change_permission(self, request, obj=None):
        """Read-only - cannot edit projects"""
        return False


class CompanyAdminFileAdmin(CompanyAdminPermissionMixin, admin.ModelAdmin):
    """Company admin sees all files in their company - READ ONLY"""
    
    list_display = [
        'original_filename', 'get_username', 'get_project',
        'status', 'get_file_size_display', 'uploaded_at'
    ]
    list_filter = ['status', 'uploaded_at']
    search_fields = ['original_filename', 'user__username', 'project__project_name']
    readonly_fields = [
        'id', 'user', 'company', 'project', 'filename', 'original_filename',
        'file', 'file_size', 'status', 'uploaded_at', 'processed_at', 
        'expires_at', 'processing_duration', 'error_message'
    ]
    
    fieldsets = (
        ('File Information', {
            'fields': ('id', 'original_filename', 'file', 'file_size', 'status')
        }),
        ('Ownership', {
            'fields': ('user', 'company', 'project')
        }),
        ('Timestamps', {
            'fields': ('uploaded_at', 'processed_at', 'expires_at', 'processing_duration')
        }),
        ('Error Info', {
            'fields': ('error_message',)
        }),
    )
    
    def get_queryset(self, request):
        """Filter to show only files in admin's company"""
        qs = super().get_queryset(request)
        if not request.user.is_superuser:
            try:
                admin_member = request.user.companymember
                return qs.filter(company=admin_member.company)
            except CompanyMember.DoesNotExist:
                return qs.none()
        return qs
    
    def get_username(self, obj):
        return obj.user.username
    get_username.short_description = 'User'
    
    def get_project(self, obj):
        return obj.project.project_name
    get_project.short_description = 'Project'
    
    def has_change_permission(self, request, obj=None):
        """Read-only - cannot edit files"""
        return False


class CompanyAdminMTOAdmin(CompanyAdminPermissionMixin, admin.ModelAdmin):
    """Company admin sees all MTO records in their company - READ ONLY"""
    
    list_display = [
        'get_filename', 'get_username', 'get_project',
        'extraction_type', 'get_total_items', 'created_at'
    ]
    list_filter = ['extraction_type', 'created_at']
    search_fields = ['uploaded_file__original_filename', 'user__username']
    readonly_fields = [
        'id', 'uploaded_file', 'user', 'company', 'project', 'extraction_type',
        'lines_data', 'valves_data', 'pumps_data', 'instruments_data', 'equipment_data',
        'total_lines', 'total_valves', 'total_pumps', 'total_instruments',
        'total_equipment', 'created_at', 'updated_at'
    ]
    
    fieldsets = (
        ('MTO Information', {
            'fields': ('id', 'uploaded_file', 'user', 'company', 'project', 'extraction_type')
        }),
        ('Summary', {
            'fields': ('total_lines', 'total_valves', 'total_pumps', 'total_instruments', 'total_equipment')
        }),
        ('Raw Data', {
            'fields': ('lines_data', 'valves_data', 'pumps_data', 'instruments_data', 'equipment_data'),
            'classes': ('collapse',)
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at')
        }),
    )
    
    def get_queryset(self, request):
        """Filter to show only MTO records in admin's company"""
        qs = super().get_queryset(request)
        if not request.user.is_superuser:
            try:
                admin_member = request.user.companymember
                return qs.filter(company=admin_member.company)
            except CompanyMember.DoesNotExist:
                return qs.none()
        return qs
    
    def get_filename(self, obj):
        return obj.uploaded_file.original_filename
    get_filename.short_description = 'File'
    
    def get_username(self, obj):
        return obj.user.username
    get_username.short_description = 'User'
    
    def get_project(self, obj):
        return obj.project.project_name
    get_project.short_description = 'Project'
    
    def get_total_items(self, obj):
        return obj.get_total_items()
    get_total_items.short_description = 'Total Items'
    
    def has_change_permission(self, request, obj=None):
        """Read-only - cannot edit MTO records"""
        return False


class CompanyAdminQueryAdmin(CompanyAdminPermissionMixin, admin.ModelAdmin):
    """Company admin sees all queries in their company - READ ONLY"""
    
    list_display = [
        'get_username', 'get_project', 'get_question_preview',
        'response_time', 'created_at'
    ]
    list_filter = ['created_at']
    search_fields = ['user__username', 'question', 'answer']
    readonly_fields = [
        'id', 'user', 'company', 'project', 'uploaded_file',
        'question', 'answer', 'suggestion', 'response_time', 'created_at'
    ]
    
    fieldsets = (
        ('Query Information', {
            'fields': ('id', 'user', 'company', 'project', 'uploaded_file')
        }),
        ('Q&A', {
            'fields': ('question', 'answer', 'suggestion', 'response_time')
        }),
        ('Timestamp', {
            'fields': ('created_at',)
        }),
    )
    
    def get_queryset(self, request):
        """Filter to show only queries in admin's company"""
        qs = super().get_queryset(request)
        if not request.user.is_superuser:
            try:
                admin_member = request.user.companymember
                return qs.filter(company=admin_member.company)
            except CompanyMember.DoesNotExist:
                return qs.none()
        return qs
    
    def get_username(self, obj):
        return obj.user.username
    get_username.short_description = 'User'
    
    def get_project(self, obj):
        return obj.project.project_name
    get_project.short_description = 'Project'
    
    def get_question_preview(self, obj):
        return obj.get_question_preview()
    get_question_preview.short_description = 'Question'
    
    def has_change_permission(self, request, obj=None):
        """Read-only - cannot edit queries"""
        return False


# ============================================================================
# REGISTER MODELS TO COMPANY ADMIN SITE
# ============================================================================

company_admin_site.register(CompanyMember, CompanyAdminMemberAdmin)
company_admin_site.register(Project, CompanyAdminProjectAdmin)
company_admin_site.register(UploadedFile, CompanyAdminFileAdmin)
company_admin_site.register(MTORecord, CompanyAdminMTOAdmin)
company_admin_site.register(QueryHistory, CompanyAdminQueryAdmin)