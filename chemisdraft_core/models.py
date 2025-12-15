# chemisdraft_core/models.py

from django.db import models, transaction
from django.contrib.auth.models import User
from django.utils import timezone
from django.db.models import F, Sum
from django.core.exceptions import ValidationError
from datetime import timedelta
import uuid
import os

def upload_to_company_directory(instance, filename):
    """Upload files to company-specific directory"""
    try:
        company_name = instance.user.companymember.company.company_name
        return f'uploads/{company_name}/{instance.user.username}/{filename}'
    except:
        return f'uploads/default/{instance.user.username}/{filename}'

# ============================================================================
# COMPANY & MEMBER MODELS
# ============================================================================

class CompanyProfile(models.Model):
    """Company/Organization Profile - Managed by SuperAdmin"""
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    # Unique 5-digit Company ID
    company_id = models.CharField(
        max_length=5, 
        unique=True, 
        editable=False,
        help_text="Unique 5-digit company identifier (auto-generated)"
    )
    
    company_name = models.CharField(max_length=200, unique=True)
    
    # Member limit enforcement
    max_members = models.IntegerField(
        default=10,
        help_text="Maximum members allowed (1 admin + 9 members)"
    )
    
    # Token Management
    total_tokens = models.BigIntegerField(default=0, help_text="Total tokens allocated by SuperAdmin")
    used_tokens = models.BigIntegerField(default=0, help_text="Total tokens used by all members")
    
    # Metadata
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='created_companies')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def save(self, *args, **kwargs):
        # Auto-generate company_id if not set
        if not self.company_id:
            self.company_id = self._generate_company_id()
        super().save(*args, **kwargs)
    
    def _generate_company_id(self):
        """Generate unique 5-digit company ID starting from 10001"""
        last_company = CompanyProfile.objects.all().order_by('-company_id').first()
        if last_company and last_company.company_id:
            try:
                last_id = int(last_company.company_id)
                new_id = last_id + 1
            except (ValueError, TypeError):
                new_id = 10001
        else:
            new_id = 10001
        
        return str(new_id).zfill(5)
    
    @property
    def remaining_tokens(self):
        """Tokens available for distribution to members"""
        allocated = self.members.aggregate(total=Sum('allocated_tokens'))['total'] or 0
        return self.total_tokens - allocated
    
    @property
    def allocated_tokens(self):
        """Total tokens already allocated to members"""
        return self.members.aggregate(total=Sum('allocated_tokens'))['total'] or 0
    
    @property
    def credits(self):
        """Convert tokens to credits (10K tokens = 1 credit)"""
        return self.total_tokens // 10000
    
    @property
    def remaining_credits(self):
        """Remaining credits available for distribution"""
        return self.remaining_tokens // 10000
    
    @property
    def current_member_count(self):
        """Current number of active members"""
        return self.members.filter(is_active=True).count()
    
    def can_add_member(self):
        """Check if company can add more members"""
        return self.current_member_count < self.max_members
    
    def get_admin(self):
        """Get company admin"""
        return self.members.filter(role='admin', is_active=True).first()
    
    def add_tokens(self, tokens, added_by):
        """SuperAdmin adds tokens to company"""
        with transaction.atomic():
            self.total_tokens = F('total_tokens') + tokens
            self.save()
            self.refresh_from_db()
            
            # Record transaction
            CompanyTokenTransaction.objects.create(
                company=self,
                transaction_type='superadmin_allocation',
                tokens_amount=tokens,
                description=f'Tokens allocated by {added_by.username}',
                performed_by=added_by,
                balance_before=self.total_tokens - tokens,
                balance_after=self.total_tokens
            )
    
    def __str__(self):
        return f"[{self.company_id}] {self.company_name} ({self.credits} credits)"
    
    class Meta:
        verbose_name = "Company Profile"
        verbose_name_plural = "Company Profiles"
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['company_id']),
            models.Index(fields=['is_active']),
        ]


class CompanyMember(models.Model):
    """Company Members - Links Users to Companies with Role and Token Allocation"""
    
    ROLE_CHOICES = [
        ('admin', 'Company Administrator'),
        ('member', 'Regular Member'),
    ]
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='companymember')
    company = models.ForeignKey(CompanyProfile, on_delete=models.CASCADE, related_name='members')
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default='member')
    
    # Token Allocation
    allocated_tokens = models.BigIntegerField(default=0, help_text="Tokens allocated by company admin")
    used_tokens = models.BigIntegerField(default=0, help_text="Tokens used by this member")
    
    # Status
    is_active = models.BooleanField(default=True)
    joined_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def save(self, *args, **kwargs):
        # Validate member limit before saving new member
        if not self.pk:  # New member
            if not self.company.can_add_member():
                raise ValidationError(
                    f"Company '{self.company.company_name}' has reached maximum member limit "
                    f"({self.company.max_members} members)"
                )
        super().save(*args, **kwargs)
    
    @property
    def remaining_tokens(self):
        """Tokens remaining for this member"""
        return self.allocated_tokens - self.used_tokens
    
    @property
    def credits(self):
        """Convert allocated tokens to credits"""
        return self.allocated_tokens // 10000
    
    @property
    def remaining_credits(self):
        """Convert remaining tokens to credits"""
        return self.remaining_tokens // 10000
    
    @property
    def used_credits(self):
        """Convert used tokens to credits"""
        return self.used_tokens // 10000
    
    def is_admin(self):
        """Check if member is company admin"""
        return self.role == 'admin'
    
    def deduct_tokens(self, input_tokens, output_tokens):
        """
        Thread-safe token deduction with database-level locking
        Deducts from both member and company used_tokens
        """
        total_usage = input_tokens + output_tokens
        
        with transaction.atomic():
            # Lock member and company records
            member = CompanyMember.objects.select_for_update().get(pk=self.pk)
            company = CompanyProfile.objects.select_for_update().get(pk=self.company.pk)
            
            if member.remaining_tokens >= total_usage:
                # Update member
                CompanyMember.objects.filter(pk=self.pk).update(
                    used_tokens=F('used_tokens') + total_usage
                )
                
                # Update company
                CompanyProfile.objects.filter(pk=company.pk).update(
                    used_tokens=F('used_tokens') + total_usage
                )
                
                # Refresh to get updated values
                self.refresh_from_db()
                return True, total_usage
            
            return False, total_usage
    
    def allocate_tokens(self, tokens, allocated_by):
        """Company admin allocates tokens to member"""
        with transaction.atomic():
            # Lock company to check remaining tokens
            company = CompanyProfile.objects.select_for_update().get(pk=self.company.pk)
            
            # Calculate actual remaining tokens inside transaction
            allocated = company.members.aggregate(total=Sum('allocated_tokens'))['total'] or 0
            remaining = company.total_tokens - allocated
            
            if tokens > remaining:
                raise ValidationError(
                    f"Insufficient tokens in company pool. Available: {remaining}, Requested: {tokens}"
                )
            
            self.allocated_tokens = F('allocated_tokens') + tokens
            self.save()
            self.refresh_from_db()
            
            # Record transaction
            MemberTokenTransaction.objects.create(
                member=self,
                transaction_type='admin_allocation',
                tokens_amount=tokens,
                description=f'Tokens allocated by {allocated_by.username}',
                performed_by=allocated_by,
                balance_before=self.allocated_tokens - tokens,
                balance_after=self.allocated_tokens
            )
    
    def has_sufficient_credits(self, estimated_tokens=1000):
        """Check if member has enough tokens"""
        return self.remaining_tokens >= estimated_tokens
    
    def __str__(self):
        return f"{self.user.username} ({self.company.company_name}) - {self.role}"
    
    class Meta:
        verbose_name = "Company Member"
        verbose_name_plural = "Company Members"
        ordering = ['-joined_at']
        unique_together = ['user', 'company']
        indexes = [
            models.Index(fields=['company', 'role']),
            models.Index(fields=['user', 'is_active']),
        ]


# ============================================================================
# PROJECT MODEL - FIXED
# ============================================================================


class Project(models.Model):
    """User projects with strict isolation - ONE PROJECT PER USER"""
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    # Ownership
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='projects')
    company = models.ForeignKey(CompanyProfile, on_delete=models.CASCADE, related_name='projects')
    
    # Project details
    project_name = models.CharField(max_length=200, default="Project 1")  # ✅ CHANGED: Default name
    description = models.TextField(blank=True, default="My default workspace")  # ✅ CHANGED: Default description
    
    # Status
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def save(self, *args, **kwargs):
        # ✅ FIXED: Better error handling for company assignment
        if not self.company_id:
            try:
                member = self.user.companymember
                self.company = member.company
            except (AttributeError, CompanyMember.DoesNotExist):
                raise ValidationError(
                    f"User '{self.user.username}' is not a member of any company. "
                    f"Cannot create project without company association."
                )
        super().save(*args, **kwargs)
    
    def __str__(self):
        return f"{self.project_name} - {self.user.username}"
    
    class Meta:
        verbose_name = "Project"
        verbose_name_plural = "Projects"
        ordering = ['-created_at']
        unique_together = ['user', 'company']  # ✅ CRITICAL: ONE PROJECT PER USER
        indexes = [
            models.Index(fields=['user', 'is_active']),
            models.Index(fields=['company', 'is_active']),
        ]

        

# ============================================================================
# TRANSACTION TRACKING MODELS
# ============================================================================

class CompanyTokenTransaction(models.Model):
    """Track company-level token transactions"""
    
    TRANSACTION_TYPES = [
        ('superadmin_allocation', 'SuperAdmin Allocation'),
        ('superadmin_deduction', 'SuperAdmin Deduction'),
    ]
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(CompanyProfile, on_delete=models.CASCADE, related_name='transactions')
    
    transaction_type = models.CharField(max_length=30, choices=TRANSACTION_TYPES)
    tokens_amount = models.BigIntegerField()
    
    description = models.CharField(max_length=300)
    performed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    
    balance_before = models.BigIntegerField()
    balance_after = models.BigIntegerField()
    
    created_at = models.DateTimeField(auto_now_add=True)
    
    @property
    def credits_amount(self):
        return self.tokens_amount / 10000
    
    class Meta:
        ordering = ['-created_at']
        verbose_name = "Company Token Transaction"
        verbose_name_plural = "Company Token Transactions"
    
    def __str__(self):
        return f"{self.company.company_name} - {self.transaction_type} ({self.credits_amount:+.2f} credits)"


class MemberTokenTransaction(models.Model):
    """Track member-level token transactions"""
    
    TRANSACTION_TYPES = [
        ('admin_allocation', 'Admin Allocation'),
        ('usage_deduction', 'Usage Deduction'),
        ('admin_refund', 'Admin Refund'),
    ]
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    member = models.ForeignKey(CompanyMember, on_delete=models.CASCADE, related_name='transactions')
    
    transaction_type = models.CharField(max_length=30, choices=TRANSACTION_TYPES)
    tokens_amount = models.BigIntegerField()
    
    description = models.CharField(max_length=300)
    performed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    
    balance_before = models.BigIntegerField()
    balance_after = models.BigIntegerField()
    
    created_at = models.DateTimeField(auto_now_add=True)
    
    @property
    def credits_amount(self):
        return self.tokens_amount / 10000
    
    class Meta:
        ordering = ['-created_at']
        verbose_name = "Member Token Transaction"
        verbose_name_plural = "Member Token Transactions"
    
    def __str__(self):
        return f"{self.member.user.username} - {self.transaction_type} ({self.credits_amount:+.2f} credits)"


class TokenUsageRecord(models.Model):
    """Detailed token usage tracking for analytics"""
    
    OPERATION_CHOICES = [
        ('mto_extraction', 'MTO Extraction'),
        ('mto_extraction_with_pms', 'MTO Extraction with PMS'),
        ('question_answer', 'Question & Answer'),
        ('excel_generation', 'Excel Generation'),
        ('pdf_analysis', 'PDF Analysis'),
    ]
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    member = models.ForeignKey(CompanyMember, on_delete=models.CASCADE, related_name='usage_records')
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='usage_records', null=True, blank=True)
    uploaded_file = models.ForeignKey('UploadedFile', on_delete=models.CASCADE, null=True, blank=True)
    query_history = models.ForeignKey('QueryHistory', on_delete=models.CASCADE, null=True, blank=True)
    
    # Token Tracking
    input_tokens = models.IntegerField(default=0)
    output_tokens = models.IntegerField(default=0)
    total_tokens = models.IntegerField(default=0)
    
    operation_type = models.CharField(max_length=30, choices=OPERATION_CHOICES)
    processing_time = models.FloatField(default=0.0)
    model_used = models.CharField(max_length=50, default='gemini-2.5-pro')
    
    created_at = models.DateTimeField(auto_now_add=True)
    
    @property
    def credits_used(self):
        return self.total_tokens / 10000
    
    class Meta:
        ordering = ['-created_at']
        verbose_name = "Token Usage Record"
        verbose_name_plural = "Token Usage Records"
    
    def __str__(self):
        return f"{self.member.user.username} - {self.operation_type} ({self.credits_used:.3f} credits)"


# ============================================================================
# FILE & DATA MODELS
# ============================================================================

class UploadedFile(models.Model):
    """PDF files uploaded by company members"""
    
    STATUS_CHOICES = [
        ('uploaded', 'Uploaded'),
        ('processing', 'Processing'),
        ('completed', 'Analysis Complete'),
        ('failed', 'Processing Failed'),
        ('expired', 'Expired'),
    ]
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    # Ownership
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='uploaded_files')
    company = models.ForeignKey(CompanyProfile, on_delete=models.CASCADE, related_name='files')
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='files')
    
    # File details
    filename = models.CharField(max_length=255)
    original_filename = models.CharField(max_length=255)
    file = models.FileField(upload_to=upload_to_company_directory, max_length=500)
    file_size = models.BigIntegerField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='uploaded')
    
    # Timestamps
    uploaded_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField()
    
    # Processing metadata
    processing_duration = models.FloatField(null=True, blank=True)
    error_message = models.TextField(blank=True)
    
    def save(self, *args, **kwargs):
        if not self.expires_at:
            from django.conf import settings
            expiry_days = getattr(settings, 'CHEMISDRAFT_FILE_EXPIRY_DAYS', 7)
            self.expires_at = timezone.now() + timedelta(days=expiry_days)
        
        # Auto-set company from user if not set
        if not self.company_id:
            try:
                self.company = self.user.companymember.company
            except (AttributeError, CompanyMember.DoesNotExist):
                pass
        
        super().save(*args, **kwargs)
    
    def is_expired(self):
        return timezone.now() > self.expires_at
    
    def get_file_size_display(self):
        size = self.file_size
        for unit in ['B', 'KB', 'MB', 'GB']:
            if size < 1024.0:
                return f"{size:.1f} {unit}"
            size /= 1024.0
        return f"{size:.1f} TB"
    
    def __str__(self):
        return f"{self.original_filename} - {self.user.username}"
    
    class Meta:
        verbose_name = "Uploaded File"
        verbose_name_plural = "Uploaded Files"
        ordering = ['-uploaded_at']
        indexes = [
            models.Index(fields=['user', 'project']),
            models.Index(fields=['company', 'status']),
        ]


class MTORecord(models.Model):
    """Material Take-Off records extracted from P&ID files"""
    
    EXTRACTION_TYPE_CHOICES = [
        ('mto', 'Material Take-Off'),
        ('bom', 'Bill of Materials'),
        ('full', 'Full Analysis'),
    ]
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    # Ownership
    uploaded_file = models.OneToOneField(UploadedFile, on_delete=models.CASCADE, related_name='mto_record')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='mto_records')
    company = models.ForeignKey(CompanyProfile, on_delete=models.CASCADE, related_name='mto_records')
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='mto_records')
    
    extraction_type = models.CharField(max_length=10, choices=EXTRACTION_TYPE_CHOICES, default='mto')
    
    # Raw JSON data
    lines_data = models.JSONField(default=list)
    valves_data = models.JSONField(default=list)
    pumps_data = models.JSONField(default=list)
    instruments_data = models.JSONField(default=list)
    equipment_data = models.JSONField(default=list)
    
    # Summary statistics
    total_lines = models.IntegerField(default=0)
    total_valves = models.IntegerField(default=0)
    total_pumps = models.IntegerField(default=0)
    total_instruments = models.IntegerField(default=0)
    total_equipment = models.IntegerField(default=0)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def save(self, *args, **kwargs):
        # Auto-set company and project from user if not set
        if not self.company_id:
            try:
                self.company = self.user.companymember.company
            except (AttributeError, CompanyMember.DoesNotExist):
                pass
        super().save(*args, **kwargs)
    
    def calculate_totals(self):
        self.total_lines = len(self.lines_data)
        self.total_valves = sum(item.get('qty', 1) for item in self.valves_data)
        self.total_pumps = len(self.pumps_data)
        self.total_instruments = len(self.instruments_data)
        self.total_equipment = len(self.equipment_data)
    
    def get_total_items(self):
        return (self.total_lines + self.total_valves + 
                self.total_pumps + self.total_instruments + self.total_equipment)
    
    def __str__(self):
        return f"MTO - {self.uploaded_file.original_filename}"
    
    class Meta:
        verbose_name = "MTO Record"
        verbose_name_plural = "MTO Records"
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'project']),
            models.Index(fields=['company']),
        ]


class QueryHistory(models.Model):
    """User questions and AI responses history"""
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    # Ownership
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='query_history')
    company = models.ForeignKey(CompanyProfile, on_delete=models.CASCADE, related_name='queries')
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='queries')
    uploaded_file = models.ForeignKey(UploadedFile, on_delete=models.CASCADE, related_name='queries', null=True, blank=True)
    
    question = models.TextField()
    answer = models.TextField()
    suggestion = models.TextField(blank=True)
    
    response_time = models.FloatField()
    created_at = models.DateTimeField(auto_now_add=True)
    
    def save(self, *args, **kwargs):
        # Auto-set company from user if not set
        if not self.company_id:
            try:
                self.company = self.user.companymember.company
            except (AttributeError, CompanyMember.DoesNotExist):
                pass
        super().save(*args, **kwargs)
    
    def get_question_preview(self):
        return self.question[:100] + "..." if len(self.question) > 100 else self.question
    
    def __str__(self):
        return f"Query by {self.user.username} at {self.created_at.strftime('%Y-%m-%d %H:%M')}"
    
    class Meta:
        verbose_name = "Query History"
        verbose_name_plural = "Query Histories"
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'project']),
            models.Index(fields=['company']),
        ]