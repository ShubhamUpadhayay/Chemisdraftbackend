# chemisdraft_core/serializers.py

from rest_framework import serializers
from django.contrib.auth.models import User
from .models import (
    CompanyProfile, CompanyMember, CompanyTokenTransaction,
    MemberTokenTransaction, TokenUsageRecord, UploadedFile,
    MTORecord, QueryHistory, Project
)

# ============================================================================
# USER & AUTHENTICATION SERIALIZERS
# ============================================================================

class UserSerializer(serializers.ModelSerializer):
    company = serializers.SerializerMethodField()
    company_id = serializers.SerializerMethodField()
    role = serializers.SerializerMethodField()
    
    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'first_name', 'last_name', 'company', 'company_id', 'role']
    
    def get_company(self, obj):
        if hasattr(obj, 'companymember'):
            return obj.companymember.company.company_name
        return None
    
    def get_company_id(self, obj):
        if hasattr(obj, 'companymember'):
            return obj.companymember.company.company_id
        return None
    
    def get_role(self, obj):
        if hasattr(obj, 'companymember'):
            return obj.companymember.get_role_display()
        return None


class RegisterSerializer(serializers.Serializer):
    company_name = serializers.CharField(max_length=200, required=True)
    username = serializers.CharField(max_length=150, required=True)
    email = serializers.EmailField(required=True)
    password = serializers.CharField(write_only=True, required=True, min_length=8)
    
    def validate_username(self, value):
        if User.objects.filter(username=value).exists():
            raise serializers.ValidationError("Username already exists")
        return value
    
    def validate_email(self, value):
        if User.objects.filter(email=value).exists():
            raise serializers.ValidationError("Email already exists")
        return value


class LoginSerializer(serializers.Serializer):
    """Custom login serializer with company_id"""
    company_id = serializers.CharField(max_length=5, required=True)
    username = serializers.CharField(max_length=150, required=True)
    password = serializers.CharField(write_only=True, required=True)


# ============================================================================
# PROJECT SERIALIZERS
# ============================================================================

class ProjectSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', read_only=True)
    company_name = serializers.CharField(source='company.company_name', read_only=True)
    company_id = serializers.CharField(source='company.company_id', read_only=True)
    
    class Meta:
        model = Project
        fields = [
            'id', 'project_name', 'description', 'username', 'company_name',
            'company_id', 'is_active', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'username', 'company_name', 'company_id', 'created_at', 'updated_at']


class ProjectCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Project
        fields = ['project_name', 'description']


# ============================================================================
# COMPANY SERIALIZERS
# ============================================================================

class CompanyMemberListSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)
    remaining_tokens = serializers.IntegerField(read_only=True)
    credits = serializers.IntegerField(read_only=True)
    remaining_credits = serializers.IntegerField(read_only=True)
    used_credits = serializers.IntegerField(read_only=True)
    
    class Meta:
        model = CompanyMember
        fields = [
            'id', 'user', 'role', 'allocated_tokens', 'used_tokens',
            'remaining_tokens', 'credits', 'remaining_credits', 'used_credits',
            'is_active', 'joined_at'
        ]


class CompanyProfileSerializer(serializers.ModelSerializer):
    admin = serializers.SerializerMethodField()
    remaining_tokens = serializers.IntegerField(read_only=True)
    allocated_tokens = serializers.IntegerField(read_only=True)
    credits = serializers.IntegerField(read_only=True)
    remaining_credits = serializers.IntegerField(read_only=True)
    member_count = serializers.SerializerMethodField()
    
    class Meta:
        model = CompanyProfile
        fields = [
            'id', 'company_id', 'company_name', 'total_tokens', 'used_tokens', 
            'allocated_tokens', 'remaining_tokens', 'credits', 'remaining_credits', 
            'admin', 'member_count', 'max_members', 'is_active', 'created_at'
        ]
    
    def get_admin(self, obj):
        admin = obj.get_admin()
        return admin.user.username if admin else None
    
    def get_member_count(self, obj):
        return f"{obj.current_member_count}/{obj.max_members}"


class CompanyProfileDetailSerializer(CompanyProfileSerializer):
    members = CompanyMemberListSerializer(many=True, read_only=True)
    created_by = UserSerializer(read_only=True)
    
    class Meta(CompanyProfileSerializer.Meta):
        fields = CompanyProfileSerializer.Meta.fields + ['members', 'created_by', 'updated_at']


# ============================================================================
# TRANSACTION SERIALIZERS
# ============================================================================

class CompanyTokenTransactionSerializer(serializers.ModelSerializer):
    company_name = serializers.CharField(source='company.company_name', read_only=True)
    company_id = serializers.CharField(source='company.company_id', read_only=True)
    performed_by_username = serializers.CharField(source='performed_by.username', read_only=True)
    credits_amount = serializers.FloatField(read_only=True)
    
    class Meta:
        model = CompanyTokenTransaction
        fields = [
            'id', 'company_name', 'company_id', 'transaction_type', 'tokens_amount', 
            'credits_amount', 'description', 'performed_by_username', 'balance_before', 
            'balance_after', 'created_at'
        ]


class MemberTokenTransactionSerializer(serializers.ModelSerializer):
    member_username = serializers.CharField(source='member.user.username', read_only=True)
    company_id = serializers.CharField(source='member.company.company_id', read_only=True)
    performed_by_username = serializers.CharField(source='performed_by.username', read_only=True)
    credits_amount = serializers.FloatField(read_only=True)
    
    class Meta:
        model = MemberTokenTransaction
        fields = [
            'id', 'member_username', 'company_id', 'transaction_type', 'tokens_amount', 
            'credits_amount', 'description', 'performed_by_username', 'balance_before', 
            'balance_after', 'created_at'
        ]


class TokenUsageRecordSerializer(serializers.ModelSerializer):
    member_username = serializers.CharField(source='member.user.username', read_only=True)
    company_name = serializers.CharField(source='member.company.company_name', read_only=True)
    company_id = serializers.CharField(source='member.company.company_id', read_only=True)
    project_name = serializers.CharField(source='project.project_name', read_only=True)
    credits_used = serializers.FloatField(read_only=True)
    file_name = serializers.CharField(source='uploaded_file.original_filename', read_only=True)
    
    class Meta:
        model = TokenUsageRecord
        fields = [
            'id', 'member_username', 'company_name', 'company_id', 'project_name',
            'operation_type', 'input_tokens', 'output_tokens', 'total_tokens', 
            'credits_used', 'processing_time', 'model_used', 'file_name', 'created_at'
        ]


# ============================================================================
# FILE & DATA SERIALIZERS
# ============================================================================

class UploadedFileSerializer(serializers.ModelSerializer):
    file_size_display = serializers.CharField(source='get_file_size_display', read_only=True)
    is_expired = serializers.BooleanField(read_only=True)
    company_name = serializers.CharField(source='company.company_name', read_only=True)
    company_id = serializers.CharField(source='company.company_id', read_only=True)
    username = serializers.CharField(source='user.username', read_only=True)
    project_name = serializers.CharField(source='project.project_name', read_only=True)
    
    class Meta:
        model = UploadedFile
        fields = [
            'id', 'filename', 'original_filename', 'file_size', 'file_size_display',
            'status', 'company_name', 'company_id', 'username', 'project_name',
            'uploaded_at', 'processed_at', 'expires_at', 'is_expired', 
            'processing_duration', 'error_message'
        ]


class MTORecordSerializer(serializers.ModelSerializer):
    uploaded_file_name = serializers.CharField(source='uploaded_file.original_filename', read_only=True)
    company_name = serializers.CharField(source='company.company_name', read_only=True)
    company_id = serializers.CharField(source='company.company_id', read_only=True)
    project_name = serializers.CharField(source='project.project_name', read_only=True)
    total_items = serializers.IntegerField(source='get_total_items', read_only=True)
    
    class Meta:
        model = MTORecord
        fields = [
            'id', 'uploaded_file_name', 'company_name', 'company_id', 'project_name',
            'extraction_type', 'lines_data', 'valves_data', 'pumps_data', 
            'instruments_data', 'equipment_data', 'total_lines', 'total_valves', 
            'total_pumps', 'total_instruments', 'total_equipment', 'total_items', 
            'created_at', 'updated_at'
        ]


class QueryHistorySerializer(serializers.ModelSerializer):
    uploaded_file_name = serializers.CharField(source='uploaded_file.original_filename', read_only=True)
    company_name = serializers.CharField(source='company.company_name', read_only=True)
    company_id = serializers.CharField(source='company.company_id', read_only=True)
    project_name = serializers.CharField(source='project.project_name', read_only=True)
    question_preview = serializers.CharField(source='get_question_preview', read_only=True)
    
    class Meta:
        model = QueryHistory
        fields = [
            'id', 'uploaded_file_name', 'company_name', 'company_id', 'project_name',
            'question', 'question_preview', 'answer', 'suggestion', 'response_time', 
            'created_at'
        ]