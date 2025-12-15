# chemisdraft_core/views.py (Part 1)

from rest_framework import generics, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth.models import User
from django.contrib.auth import authenticate
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.db import transaction
from django.db.models import Sum
from django.core.exceptions import ValidationError

from .models import (
    CompanyProfile, CompanyMember, CompanyTokenTransaction,
    MemberTokenTransaction, TokenUsageRecord, UploadedFile,
    MTORecord, QueryHistory, Project
)
from .serializers import (
    UserSerializer, RegisterSerializer, LoginSerializer,
    CompanyProfileSerializer, CompanyProfileDetailSerializer,
    CompanyMemberListSerializer, CompanyTokenTransactionSerializer,
    MemberTokenTransactionSerializer, TokenUsageRecordSerializer,
    UploadedFileSerializer, MTORecordSerializer, QueryHistorySerializer,
    ProjectSerializer, ProjectCreateSerializer
)
from .permissions import (
    IsSuperAdmin, IsCompanyAdmin, IsCompanyMember, IsOwnerOrCompanyAdmin
)

import uuid

# ============================================================================
# AUTHENTICATION VIEWS
# ============================================================================

@api_view(['POST'])
@permission_classes([AllowAny])
def login_with_company_id(request):
    """
    Login with Company ID + Username + Password
    
    Request Body:
    {
        "company_id": "10001",
        "username": "johndoe",
        "password": "securepassword"
    }
    
    Returns JWT tokens + user info
    """
    try:
        serializer = LoginSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({
                'status': 'error',
                'errors': serializer.errors
            }, status=status.HTTP_400_BAD_REQUEST)
        
        company_id = serializer.validated_data['company_id']
        username = serializer.validated_data['username']
        password = serializer.validated_data['password']
        
        # Authenticate using custom backend
        user = authenticate(
            request=request,
            company_id=company_id,
            username=username,
            password=password
        )
        
        if user is None:
            return Response({
                'status': 'error',
                'message': 'Invalid credentials. Please check Company ID, Username, and Password.'
            }, status=status.HTTP_401_UNAUTHORIZED)
        
        # Generate JWT tokens
        refresh = RefreshToken.for_user(user)
        
        # Get user data
        user_data = UserSerializer(user).data
        
        # Add member info if exists
        if hasattr(user, 'companymember'):
            member = user.companymember
            user_data['member_info'] = {
                'company_id': member.company.company_id,
                'company_name': member.company.company_name,
                'role': member.role,
                'credits': member.credits,
                'remaining_credits': member.remaining_credits,
                'is_active': member.is_active
            }
        
        return Response({
            'status': 'success',
            'data': {
                'user': user_data,
                'tokens': {
                    'access': str(refresh.access_token),
                    'refresh': str(refresh)
                }
            }
        }, status=status.HTTP_200_OK)
    
    except Exception as e:
        return Response({
            'status': 'error',
            'message': str(e)
        }, status=status.HTTP_400_BAD_REQUEST)




@api_view(['POST'])
@permission_classes([AllowAny])
def register_user(request):
    """
    Register new user with company
    
    Request Body:
    {
        "company_name": "Acme Corporation",
        "username": "johndoe",
        "email": "john@example.com",
        "password": "securepassword"
    }
    
    Logic:
    - If company exists AND has space → Add user as MEMBER (not admin)
    - If company doesn't exist → Create company + add user as MEMBER (not admin)
    - SuperAdmin must manually assign admin role later
    """
    try:
        serializer = RegisterSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({
                'status': 'error',
                'errors': serializer.errors
            }, status=status.HTTP_400_BAD_REQUEST)
        
        company_name = serializer.validated_data['company_name']
        username = serializer.validated_data['username']
        email = serializer.validated_data['email']
        password = serializer.validated_data['password']
        
        with transaction.atomic():
            # Create user
            user = User.objects.create_user(
                username=username,
                email=email,
                password=password
            )
            
            # Check if company exists
            try:
                company = CompanyProfile.objects.get(company_name=company_name)
                
                # Check if company has space
                if not company.can_add_member():
                    user.delete()  # Rollback user creation
                    return Response({
                        'status': 'error',
                        'message': f'Company "{company_name}" has reached maximum member limit ({company.max_members} members)'
                    }, status=status.HTTP_400_BAD_REQUEST)
                
                created = False
                message = f'Added to existing company "{company_name}". Contact SuperAdmin to assign admin role if needed.'
                
            except CompanyProfile.DoesNotExist:
                # Create new company
                company = CompanyProfile.objects.create(
                    company_name=company_name,
                    created_by=user
                )
                created = True
                message = f'Company created successfully with ID: {company.company_id}. You are a regular member. Contact SuperAdmin to: (1) Allocate tokens (2) Assign admin role if needed.'
            
            # CRITICAL FIX: Always create as 'member', never as 'admin'
            CompanyMember.objects.create(
                user=user,
                company=company,
                role='member',  # ALWAYS MEMBER - SuperAdmin assigns admin later
                allocated_tokens=0,
                used_tokens=0
            )
            
            return Response({
                'status': 'success',
                'message': message,
                'data': {
                    'user_id': user.id,
                    'username': user.username,
                    'company': company.company_name,
                    'company_id': company.company_id,
                    'role': 'member',  # Always member
                    'company_created': created
                }
            }, status=status.HTTP_201_CREATED)
    
    except Exception as e:
        return Response({
            'status': 'error',
            'message': str(e)
        }, status=status.HTTP_400_BAD_REQUEST)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_current_user(request):
    """Get current user profile with company info"""
    try:
        user_serializer = UserSerializer(request.user)
        
        response_data = {
            'status': 'success',
            'data': user_serializer.data
        }
        
        # Add company member info if exists
        if hasattr(request.user, 'companymember'):
            member = request.user.companymember
            response_data['data']['member_info'] = {
                'company_id': member.company.company_id,
                'company_name': member.company.company_name,
                'role': member.role,
                'credits': member.credits,
                'remaining_credits': member.remaining_credits,
                'used_credits': member.used_credits,
                'allocated_tokens': member.allocated_tokens,
                'remaining_tokens': member.remaining_tokens,
                'is_active': member.is_active
            }
        
        return Response(response_data, status=status.HTTP_200_OK)
    
    except Exception as e:
        return Response({
            'status': 'error',
            'message': str(e)
        }, status=status.HTTP_400_BAD_REQUEST)


# ============================================================================
# SUPERADMIN VIEWS - Company Management
# ============================================================================

@api_view(['GET', 'POST'])
@permission_classes([IsSuperAdmin])
def superadmin_companies(request):
    """
    GET: List all companies
    POST: Create new company (SuperAdmin only)
    """
    if request.method == 'GET':
        companies = CompanyProfile.objects.all()
        serializer = CompanyProfileSerializer(companies, many=True)
        return Response({
            'status': 'success',
            'data': serializer.data
        }, status=status.HTTP_200_OK)
    
    elif request.method == 'POST':
        try:
            company_name = request.data.get('company_name')
            initial_tokens = request.data.get('initial_tokens', 0)
            admin_username = request.data.get('admin_username')
            max_members = request.data.get('max_members', 10)
            
            if not company_name:
                return Response({
                    'status': 'error',
                    'message': 'company_name is required'
                }, status=status.HTTP_400_BAD_REQUEST)
            
            with transaction.atomic():
                # Create company
                company = CompanyProfile.objects.create(
                    company_name=company_name,
                    total_tokens=initial_tokens,
                    max_members=max_members,
                    created_by=request.user
                )
                
                # Record transaction if tokens allocated
                if initial_tokens > 0:
                    CompanyTokenTransaction.objects.create(
                        company=company,
                        transaction_type='superadmin_allocation',
                        tokens_amount=initial_tokens,
                        description=f'Initial allocation by SuperAdmin',
                        performed_by=request.user,
                        balance_before=0,
                        balance_after=initial_tokens
                    )
                
                # If admin username provided, create/assign admin
                admin_member = None
                if admin_username:
                    admin_user = User.objects.filter(username=admin_username).first()
                    if admin_user:
                        admin_member = CompanyMember.objects.create(
                            user=admin_user,
                            company=company,
                            role='admin',
                            allocated_tokens=0
                        )
                
                return Response({
                    'status': 'success',
                    'message': 'Company created successfully',
                    'data': {
                        'company_id': str(company.id),
                        'company_code': company.company_id,
                        'company_name': company.company_name,
                        'total_tokens': company.total_tokens,
                        'credits': company.credits,
                        'max_members': company.max_members,
                        'admin': admin_member.user.username if admin_member else None
                    }
                }, status=status.HTTP_201_CREATED)
        
        except Exception as e:
            return Response({
                'status': 'error',
                'message': str(e)
            }, status=status.HTTP_400_BAD_REQUEST)


@api_view(['GET', 'PATCH', 'DELETE'])
@permission_classes([IsSuperAdmin])
def superadmin_company_detail(request, company_id):
    """
    GET: Get company details
    PATCH: Update company
    DELETE: Delete company
    """
    company = get_object_or_404(CompanyProfile, id=company_id)
    
    if request.method == 'GET':
        serializer = CompanyProfileDetailSerializer(company)
        return Response({
            'status': 'success',
            'data': serializer.data
        }, status=status.HTTP_200_OK)
    
    elif request.method == 'PATCH':
        try:
            if 'is_active' in request.data:
                company.is_active = request.data['is_active']
                company.save()
            
            if 'company_name' in request.data:
                company.company_name = request.data['company_name']
                company.save()
            
            if 'max_members' in request.data:
                new_max = int(request.data['max_members'])
                if new_max < company.current_member_count:
                    return Response({
                        'status': 'error',
                        'message': f'Cannot set max_members below current member count ({company.current_member_count})'
                    }, status=status.HTTP_400_BAD_REQUEST)
                company.max_members = new_max
                company.save()
            
            return Response({
                'status': 'success',
                'message': 'Company updated successfully',
                'data': CompanyProfileSerializer(company).data
            }, status=status.HTTP_200_OK)
        
        except Exception as e:
            return Response({
                'status': 'error',
                'message': str(e)
            }, status=status.HTTP_400_BAD_REQUEST)
    
    elif request.method == 'DELETE':
        company_name = company.company_name
        company.delete()
        return Response({
            'status': 'success',
            'message': f'Company "{company_name}" deleted successfully'
        }, status=status.HTTP_200_OK)


@api_view(['POST'])
@permission_classes([IsSuperAdmin])
def superadmin_allocate_tokens(request, company_id):
    """
    SuperAdmin allocates tokens to company
    
    Request Body:
    {
        "tokens": 1000000  # Amount to add (positive) or deduct (negative)
    }
    """
    try:
        company = get_object_or_404(CompanyProfile, id=company_id)
        tokens = request.data.get('tokens')
        
        if tokens is None:
            return Response({
                'status': 'error',
                'message': 'tokens field is required'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        tokens = int(tokens)
        
        with transaction.atomic():
            balance_before = company.total_tokens
            company.add_tokens(tokens, request.user)
            
            return Response({
                'status': 'success',
                'message': f'{"Added" if tokens > 0 else "Deducted"} {abs(tokens)} tokens',
                'data': {
                    'company_name': company.company_name,
                    'company_id': company.company_id,
                    'tokens_changed': tokens,
                    'credits_changed': tokens / 10000,
                    'balance_before': balance_before,
                    'balance_after': company.total_tokens,
                    'remaining_credits': company.remaining_credits
                }
            }, status=status.HTTP_200_OK)
    
    except Exception as e:
        return Response({
            'status': 'error',
            'message': str(e)
        }, status=status.HTTP_400_BAD_REQUEST)


@api_view(['PATCH'])
@permission_classes([IsSuperAdmin])
def superadmin_change_admin(request, company_id):
    """
    Change company admin
    
    Request Body:
    {
        "new_admin_username": "johndoe"
    }
    """
    try:
        company = get_object_or_404(CompanyProfile, id=company_id)
        new_admin_username = request.data.get('new_admin_username')
        
        if not new_admin_username:
            return Response({
                'status': 'error',
                'message': 'new_admin_username is required'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        new_admin_user = get_object_or_404(User, username=new_admin_username)
        
        with transaction.atomic():
            # Check if user is already a member of this company
            try:
                member = CompanyMember.objects.get(user=new_admin_user, company=company)
                # Change existing member to admin
                old_role = member.role
                member.role = 'admin'
                member.save()
                message = f'Changed {new_admin_username} from {old_role} to admin'
            except CompanyMember.DoesNotExist:
                # Check if company has space
                if not company.can_add_member():
                    return Response({
                        'status': 'error',
                        'message': f'Company has reached maximum member limit'
                    }, status=status.HTTP_400_BAD_REQUEST)
                
                # Add user as admin
                member = CompanyMember.objects.create(
                    user=new_admin_user,
                    company=company,
                    role='admin',
                    allocated_tokens=0
                )
                message = f'Added {new_admin_username} as admin'
            
            return Response({
                'status': 'success',
                'message': message,
                'data': {
                    'company_name': company.company_name,
                    'company_id': company.company_id,
                    'new_admin': new_admin_username
                }
            }, status=status.HTTP_200_OK)
    
    except Exception as e:
        return Response({
            'status': 'error',
            'message': str(e)
        }, status=status.HTTP_400_BAD_REQUEST)


# ============================================================================
# COMPANY ADMIN VIEWS - Member Management
# ============================================================================

@api_view(['GET'])
@permission_classes([IsCompanyAdmin])
def admin_company_overview(request):
    """Get company overview for admin"""
    try:
        member = request.user.companymember
        company = member.company
        
        # Get statistics
        members = company.members.filter(is_active=True)
        total_members = members.count()
        total_allocated = members.aggregate(total=Sum('allocated_tokens'))['total'] or 0
        total_used = members.aggregate(total=Sum('used_tokens'))['total'] or 0
        
        return Response({
            'status': 'success',
            'data': {
                'company': CompanyProfileSerializer(company).data,
                'statistics': {
                    'total_members': total_members,
                    'max_members': company.max_members,
                    'available_slots': company.max_members - total_members,
                    'total_allocated_tokens': total_allocated,
                    'total_allocated_credits': total_allocated / 10000,
                    'total_used_tokens': total_used,
                    'total_used_credits': total_used / 10000,
                    'unallocated_tokens': company.remaining_tokens,
                    'unallocated_credits': company.remaining_credits
                }
            }
        }, status=status.HTTP_200_OK)
    
    except Exception as e:
        return Response({
            'status': 'error',
            'message': str(e)
        }, status=status.HTTP_400_BAD_REQUEST)


@api_view(['GET'])
@permission_classes([IsCompanyAdmin])
def admin_company_members(request):
    """List all members in admin's company"""
    try:
        member = request.user.companymember
        company = member.company
        
        members = company.members.all()
        serializer = CompanyMemberListSerializer(members, many=True)
        
        return Response({
            'status': 'success',
            'data': serializer.data
        }, status=status.HTTP_200_OK)
    
    except Exception as e:
        return Response({
            'status': 'error',
            'message': str(e)
        }, status=status.HTTP_400_BAD_REQUEST)


@api_view(['POST'])
@permission_classes([IsCompanyAdmin])
def admin_allocate_tokens(request, member_id):
    """
    Company admin allocates tokens to member
    
    Request Body:
    {
        "tokens": 100000  # Amount to allocate
    }
    """
    try:
        admin_member = request.user.companymember
        company = admin_member.company
        
        # Get target member
        target_member = get_object_or_404(
            CompanyMember, 
            id=member_id, 
            company=company
        )
        
        tokens = request.data.get('tokens')
        if tokens is None:
            return Response({
                'status': 'error',
                'message': 'tokens field is required'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        tokens = int(tokens)
        
        if tokens <= 0:
            return Response({
                'status': 'error',
                'message': 'tokens must be positive'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        with transaction.atomic():
            # Use allocate_tokens method which handles validation
            try:
                target_member.allocate_tokens(tokens, request.user)
                
                return Response({
                    'status': 'success',
                    'message': f'Allocated {tokens} tokens to {target_member.user.username}',
                    'data': {
                        'member': target_member.user.username,
                        'tokens_allocated': tokens,
                        'credits_allocated': tokens / 10000,
                        'member_total_tokens': target_member.allocated_tokens,
                        'member_total_credits': target_member.credits,
                        'company_remaining_tokens': company.remaining_tokens,
                        'company_remaining_credits': company.remaining_credits
                    }
                }, status=status.HTTP_200_OK)
                
            except ValidationError as e:
                return Response({
                    'status': 'error',
                    'message': str(e),
                    'available_tokens': company.remaining_tokens,
                    'available_credits': company.remaining_credits
                }, status=status.HTTP_400_BAD_REQUEST)
    
    except Exception as e:
        return Response({
            'status': 'error',
            'message': str(e)
        }, status=status.HTTP_400_BAD_REQUEST)


@api_view(['PATCH'])
@permission_classes([IsCompanyAdmin])
def admin_toggle_member_status(request, member_id):
    """Activate/deactivate member"""
    try:
        admin_member = request.user.companymember
        company = admin_member.company
        
        target_member = get_object_or_404(
            CompanyMember, 
            id=member_id, 
            company=company
        )
        
        # Don't allow deactivating self
        if target_member.user == request.user:
            return Response({
                'status': 'error',
                'message': 'Cannot deactivate yourself'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        target_member.is_active = not target_member.is_active
        target_member.save()
        
        return Response({
            'status': 'success',
            'message': f'Member {"activated" if target_member.is_active else "deactivated"}',
            'data': {
                'member': target_member.user.username,
                'is_active': target_member.is_active
            }
        }, status=status.HTTP_200_OK)
    
    except Exception as e:
        return Response({
            'status': 'error',
            'message': str(e)
        }, status=status.HTTP_400_BAD_REQUEST)
    

class ProjectListView(generics.ListAPIView):
    """
    List user's project (will always be just "Project 1")
    Admins see all company projects
    """
    serializer_class = ProjectSerializer
    permission_classes = [IsCompanyMember]
    
    def get_queryset(self):
        try:
            member = self.request.user.companymember
            
            # Company admin sees all company projects
            if member.role == 'admin':
                return Project.objects.filter(company=member.company, is_active=True)
            
            # Regular members see only their project
            return Project.objects.filter(user=self.request.user, is_active=True)
        except CompanyMember.DoesNotExist:
            return Project.objects.none()


class ProjectDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    Retrieve, update, or delete a project
    Only project owner or company admin can access
    """
    serializer_class = ProjectSerializer
    permission_classes = [IsCompanyMember, IsOwnerOrCompanyAdmin]
    
    def get_queryset(self):
        member = self.request.user.companymember
        
        # Company admin sees all company projects
        if member.role == 'admin':
            return Project.objects.filter(company=member.company)
        
        # Regular members see only their projects
        return Project.objects.filter(user=self.request.user)
    
    def perform_update(self, serializer):
        """Only allow updating description (not name - always "Project 1")"""
        # Prevent changing project_name
        serializer.save(project_name="Project 1")
    
    def perform_destroy(self, instance):
        """Soft delete - mark as inactive"""
        instance.is_active = False
        instance.save()


# ============================================================================
# MEMBER VIEWS - Credits & Usage
# ============================================================================

@api_view(['GET'])
@permission_classes([IsCompanyMember])
def get_user_credits(request):
    """Get current user credit balance"""
    try:
        member = request.user.companymember
        
        # Get project count
        project_count = Project.objects.filter(user=request.user, is_active=True).count()
        
        return Response({
            'status': 'success',
            'data': {
                'company': member.company.company_name,
                'company_id': member.company.company_id,
                'role': member.get_role_display(),
                'credits': member.credits,
                'remaining_credits': member.remaining_credits,
                'used_credits': member.used_credits,
                'allocated_tokens': member.allocated_tokens,
                'used_tokens': member.used_tokens,
                'remaining_tokens': member.remaining_tokens,
                'is_active': member.is_active,
                'project_count': project_count
            }
        }, status=status.HTTP_200_OK)
    
    except Exception as e:
        return Response({
            'status': 'error',
            'message': str(e)
        }, status=status.HTTP_400_BAD_REQUEST)


@api_view(['POST'])
@permission_classes([IsCompanyMember])
def deduct_credits(request):
    """
    Deduct credits after AI operation
    
    Request Body:
    {
        "input_tokens": 1000,
        "output_tokens": 500,
        "operation_type": "mto_extraction",
        "project_id": "uuid-string",  # REQUIRED
        "file_id": "uuid-string",  # Optional
        "query_id": "uuid-string",  # Optional
        "processing_time": 2.5
    }
    """
    try:
        member = request.user.companymember
        
        # Check if member is active
        if not member.is_active:
            return Response({
                'status': 'error',
                'message': 'Your account is inactive. Contact your company admin.'
            }, status=status.HTTP_403_FORBIDDEN)
        
        # Validate project_id is provided
        project_id = request.data.get('project_id')
        if not project_id:
            return Response({
                'status': 'error',
                'message': 'project_id is required'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        # Verify project belongs to user
        try:
            project = Project.objects.get(
                id=project_id,
                user=request.user,
                company=member.company,
                is_active=True
            )
        except Project.DoesNotExist:
            return Response({
                'status': 'error',
                'message': 'Invalid project or access denied'
            }, status=status.HTTP_403_FORBIDDEN)
        
        input_tokens = request.data.get('input_tokens', 0)
        output_tokens = request.data.get('output_tokens', 0)
        operation_type = request.data.get('operation_type', 'question_answer')
        file_id = request.data.get('file_id')
        query_id = request.data.get('query_id')
        processing_time = request.data.get('processing_time', 0.0)
        
        success, total_usage = member.deduct_tokens(input_tokens, output_tokens)
        
        if success:
            with transaction.atomic():
                # Record usage
                usage_record = TokenUsageRecord.objects.create(
                    member=member,
                    project=project,
                    uploaded_file_id=file_id,
                    query_history_id=query_id,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    total_tokens=total_usage,
                    operation_type=operation_type,
                    processing_time=processing_time
                )
                
                # Record transaction
                MemberTokenTransaction.objects.create(
                    member=member,
                    transaction_type='usage_deduction',
                    tokens_amount=-total_usage,
                    description=f'{operation_type.replace("_", " ").title()} - {total_usage} tokens',
                    balance_before=member.used_tokens - total_usage,
                    balance_after=member.used_tokens
                )
            
            return Response({
                'status': 'success',
                'data': {
                    'tokens_used': total_usage,
                    'credits_used': total_usage / 10000,
                    'remaining_credits': member.remaining_credits,
                    'remaining_tokens': member.remaining_tokens
                }
            }, status=status.HTTP_200_OK)
        else:
            return Response({
                'status': 'error',
                'message': 'Insufficient credits',
                'required_tokens': total_usage,
                'required_credits': total_usage / 10000,
                'available_tokens': member.remaining_tokens,
                'available_credits': member.remaining_credits
            }, status=status.HTTP_402_PAYMENT_REQUIRED)
    
    except Exception as e:
        return Response({
            'status': 'error',
            'message': str(e)
        }, status=status.HTTP_400_BAD_REQUEST)


@api_view(['GET'])
@permission_classes([IsCompanyMember])
def get_usage_history(request):
    """Get user's token usage history with project filter"""
    try:
        member = request.user.companymember
        project_id = request.query_params.get('project_id')
        
        usage_records = TokenUsageRecord.objects.filter(member=member)
        
        # Filter by project if provided
        if project_id:
            usage_records = usage_records.filter(project_id=project_id)
        
        usage_records = usage_records[:50]
        serializer = TokenUsageRecordSerializer(usage_records, many=True)
        
        return Response({
            'status': 'success',
            'data': serializer.data
        }, status=status.HTTP_200_OK)
    
    except Exception as e:
        return Response({
            'status': 'error',
            'message': str(e)
        }, status=status.HTTP_400_BAD_REQUEST)


@api_view(['GET'])
@permission_classes([IsCompanyMember])
def get_member_transactions(request):
    """Get user's credit transaction history"""
    try:
        member = request.user.companymember
        transactions = MemberTokenTransaction.objects.filter(member=member)[:50]
        serializer = MemberTokenTransactionSerializer(transactions, many=True)
        
        return Response({
            'status': 'success',
            'data': serializer.data
        }, status=status.HTTP_200_OK)
    
    except Exception as e:
        return Response({
            'status': 'error',
            'message': str(e)
        }, status=status.HTTP_400_BAD_REQUEST)


# ============================================================================
# FILE MANAGEMENT VIEWS - WITH PROJECT ISOLATION
# ============================================================================

class UserFilesListView(generics.ListAPIView):
    """
    List all files for authenticated user or company (for admins)
    Filtered by project
    """
    serializer_class = UploadedFileSerializer
    permission_classes = [IsCompanyMember]
    
    def get_queryset(self):
        member = self.request.user.companymember
        project_id = self.request.query_params.get('project_id')
        
        # Company admin sees all company files
        if member.role == 'admin':
            queryset = UploadedFile.objects.filter(company=member.company)
        else:
            # Regular members see only their files
            queryset = UploadedFile.objects.filter(user=self.request.user)
        
        # Filter by project if provided
        if project_id:
            queryset = queryset.filter(project_id=project_id)
        
        return queryset.order_by('-uploaded_at')


@api_view(['POST'])
@permission_classes([IsCompanyMember])
def store_uploaded_file(request):
    """
    Store uploaded PDF file - AUTO-CREATES Project 1 if needed
    
    Request Body (form-data):
    - file: PDF file
    """
    try:
        member = request.user.companymember
        
        # Check if member is active
        if not member.is_active:
            return Response({
                'status': 'error',
                'message': 'Your account is inactive'
            }, status=status.HTTP_403_FORBIDDEN)
        
        # ✅ AUTO-CREATE OR GET "Project 1"
        project, created = Project.objects.get_or_create(
            user=request.user,
            company=member.company,
            defaults={
                'project_name': 'Project 1',
                'description': 'My default workspace',
                'is_active': True
            }
        )
        
        print(f"{'✅ Created' if created else '✅ Using existing'} Project 1 for {request.user.username}")
        
        # Check credits before upload
        if not member.has_sufficient_credits(estimated_tokens=50000):
            return Response({
                'status': 'error',
                'message': 'Insufficient credits for file processing',
                'remaining_credits': member.remaining_credits
            }, status=status.HTTP_402_PAYMENT_REQUIRED)
        
        uploaded_file = request.FILES.get('file')
        if not uploaded_file:
            return Response({
                'status': 'error',
                'message': 'No file provided'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        # Validate file type
        if not uploaded_file.name.endswith('.pdf'):
            return Response({
                'status': 'error',
                'message': 'Only PDF files are allowed'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        # Create file record
        file_obj = UploadedFile.objects.create(
            user=request.user,
            company=member.company,
            project=project,  # ✅ Always uses "Project 1"
            filename=f"{uuid.uuid4()}_{uploaded_file.name}",
            original_filename=uploaded_file.name,
            file=uploaded_file,
            file_size=uploaded_file.size,
            status='uploaded'
        )
        
        print(f"✅ File uploaded: {uploaded_file.name} to Project 1")
        
        return Response({
            'status': 'success',
            'data': {
                'file_id': str(file_obj.id),
                'filename': file_obj.original_filename,
                'file_size': file_obj.get_file_size_display(),
                'project_id': str(project.id),  # ✅ Return project_id
                'project_name': 'Project 1',
                'is_first_upload': created  # ✅ Tell frontend if project just created
            }
        }, status=status.HTTP_201_CREATED)
    
    except Exception as e:
        print(f"❌ File upload error: {str(e)}")
        import traceback
        traceback.print_exc()
        return Response({
            'status': 'error',
            'message': str(e)
        }, status=status.HTTP_400_BAD_REQUEST)


# ============================================================================
# MTO VIEWS - WITH PROJECT ISOLATION
# ============================================================================

class MTORecordListView(generics.ListAPIView):
    """List MTO records with project filtering"""
    serializer_class = MTORecordSerializer
    permission_classes = [IsCompanyMember]
    
    def get_queryset(self):
        member = self.request.user.companymember
        project_id = self.request.query_params.get('project_id')
        
        # Company admin sees all company MTO records
        if member.role == 'admin':
            queryset = MTORecord.objects.filter(company=member.company)
        else:
            # Regular members see only their records
            queryset = MTORecord.objects.filter(user=self.request.user)
        
        # Filter by project if provided
        if project_id:
            queryset = queryset.filter(project_id=project_id)
        
        return queryset.order_by('-created_at')


class MTORecordDetailView(generics.RetrieveAPIView):
    """Retrieve specific MTO record"""
    serializer_class = MTORecordSerializer
    permission_classes = [IsCompanyMember, IsOwnerOrCompanyAdmin]
    queryset = MTORecord.objects.all()


@api_view(['POST'])
@permission_classes([IsCompanyMember])
def store_analysis_results(request):
    """
    Store analysis results from Node backend
    
    Request Body:
    {
        "file_id": "uuid-string",
        "project_id": "uuid-string",  # REQUIRED
        "mto_data": {
            "extraction_type": "mto",
            "lines": [...],
            "valves": [...],
            "pumps": [...],
            "instruments": [...],
            "equipment": [...]
        },
        "processing_duration": 15.5
    }
    """
    try:
        member = request.user.companymember
        
        file_id = request.data.get('file_id')
        project_id = request.data.get('project_id')
        mto_data = request.data.get('mto_data', {})
        processing_duration = request.data.get('processing_duration', 0)
        
        # Validate project
        if not project_id:
            return Response({
                'status': 'error',
                'message': 'project_id is required'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            project = Project.objects.get(
                id=project_id,
                user=request.user,
                company=member.company,
                is_active=True
            )
        except Project.DoesNotExist:
            return Response({
                'status': 'error',
                'message': 'Invalid project or access denied'
            }, status=status.HTTP_403_FORBIDDEN)
        
        # Get uploaded file
        uploaded_file = get_object_or_404(
            UploadedFile, 
            id=file_id, 
            user=request.user,
            company=member.company,
            project=project
        )
        
        # Update file status
        uploaded_file.status = 'completed'
        uploaded_file.processed_at = timezone.now()
        uploaded_file.processing_duration = processing_duration
        uploaded_file.save()
        
        # Create MTO record
        mto_record = MTORecord.objects.create(
            uploaded_file=uploaded_file,
            user=request.user,
            company=member.company,
            project=project,
            extraction_type=mto_data.get('extraction_type', 'mto'),
            lines_data=mto_data.get('lines', []),
            valves_data=mto_data.get('valves', []),
            pumps_data=mto_data.get('pumps', []),
            instruments_data=mto_data.get('instruments', []),
            equipment_data=mto_data.get('equipment', [])
        )
        mto_record.calculate_totals()
        mto_record.save()
        
        return Response({
            'status': 'success',
            'data': {
                'file_id': str(uploaded_file.id),
                'mto_id': str(mto_record.id),
                'project_id': str(project.id)
            }
        }, status=status.HTTP_201_CREATED)
    
    except Exception as e:
        return Response({
            'status': 'error',
            'message': str(e)
        }, status=status.HTTP_400_BAD_REQUEST)


# ============================================================================
# QUERY HISTORY VIEWS - WITH PROJECT ISOLATION
# ============================================================================

class QueryHistoryListView(generics.ListAPIView):
    """List query history with project filtering"""
    serializer_class = QueryHistorySerializer
    permission_classes = [IsCompanyMember]
    
    def get_queryset(self):
        member = self.request.user.companymember
        project_id = self.request.query_params.get('project_id')
        
        # Company admin sees all company queries
        if member.role == 'admin':
            queryset = QueryHistory.objects.filter(company=member.company)
        else:
            # Regular members see only their queries
            queryset = QueryHistory.objects.filter(user=self.request.user)
        
        # Filter by project if provided
        if project_id:
            queryset = queryset.filter(project_id=project_id)
        
        return queryset.order_by('-created_at')


@api_view(['POST'])
@permission_classes([IsCompanyMember])
def store_query_history(request):
    """
    Store Q&A history
    
    Request Body:
    {
        "project_id": "uuid-string",  # REQUIRED
        "file_id": "uuid-string",  # Optional
        "question": "What valves are in this P&ID?",
        "answer": "There are 5 butterfly valves...",
        "suggestion": "Consider adding pressure ratings...",
        "response_time": 2.5
    }
    """
    try:
        member = request.user.companymember
        
        project_id = request.data.get('project_id')
        if not project_id:
            return Response({
                'status': 'error',
                'message': 'project_id is required'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        # Validate project
        try:
            project = Project.objects.get(
                id=project_id,
                user=request.user,
                company=member.company,
                is_active=True
            )
        except Project.DoesNotExist:
            return Response({
                'status': 'error',
                'message': 'Invalid project or access denied'
            }, status=status.HTTP_403_FORBIDDEN)
        
        file_id = request.data.get('file_id')
        uploaded_file = None
        
        if file_id:
            uploaded_file = get_object_or_404(
                UploadedFile, 
                id=file_id, 
                user=request.user,
                company=member.company,
                project=project
            )
        
        query = QueryHistory.objects.create(
            user=request.user,
            company=member.company,
            project=project,
            uploaded_file=uploaded_file,
            question=request.data.get('question', ''),
            answer=request.data.get('answer', ''),
            suggestion=request.data.get('suggestion', ''),
            response_time=request.data.get('response_time', 0)
        )
        
        return Response({
            'status': 'success',
            'data': {
                'query_id': str(query.id),
                'project_id': str(project.id)
            }
        }, status=status.HTTP_201_CREATED)
    
    except Exception as e:
        return Response({
            'status': 'error',
            'message': str(e)
        }, status=status.HTTP_400_BAD_REQUEST)
    

# ============================================================================
# NEW ENDPOINT: GET USER'S PROJECT
# ============================================================================

@api_view(['GET'])
@permission_classes([IsCompanyMember])
def get_user_project(request):
    """
    Get user's Project 1 (or create if doesn't exist)
    This is called when user logs in to check if they have a project
    """
    try:
        member = request.user.companymember
        
        # Get or create Project 1
        project, created = Project.objects.get_or_create(
            user=request.user,
            company=member.company,
            defaults={
                'project_name': 'Project 1',
                'description': 'My default workspace',
                'is_active': True
            }
        )
        
        # Get project statistics
        file_count = UploadedFile.objects.filter(
            project=project,
            user=request.user
        ).count()
        
        mto_count = MTORecord.objects.filter(
            project=project,
            user=request.user
        ).count()
        
        return Response({
            'status': 'success',
            'data': {
                'project': ProjectSerializer(project).data,
                'statistics': {
                    'file_count': file_count,
                    'mto_count': mto_count,
                    'is_new': created
                },
                'message': 'Project created successfully' if created else 'Project loaded'
            }
        }, status=status.HTTP_200_OK)
    
    except Exception as e:
        return Response({
            'status': 'error',
            'message': str(e)
        }, status=status.HTTP_400_BAD_REQUEST)