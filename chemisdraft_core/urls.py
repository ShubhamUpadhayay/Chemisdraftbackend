# chemisdraft_core/urls.py - ADD NEW ENDPOINT

from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView
from . import views

app_name = 'chemisdraft_core'

urlpatterns = [
    # ============================================================================
    # AUTHENTICATION
    # ============================================================================
    path('auth/login/', views.login_with_company_id, name='login_with_company_id'),
    path('auth/register/', views.register_user, name='register'),
    path('auth/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('auth/me/', views.get_current_user, name='current_user'),
    
    # ============================================================================
    # SUPERADMIN - Company Management
    # ============================================================================
    path('superadmin/companies/', views.superadmin_companies, name='superadmin_companies'),
    path('superadmin/companies/<uuid:company_id>/', views.superadmin_company_detail, name='superadmin_company_detail'),
    path('superadmin/companies/<uuid:company_id>/allocate/', views.superadmin_allocate_tokens, name='superadmin_allocate_tokens'),
    path('superadmin/companies/<uuid:company_id>/change-admin/', views.superadmin_change_admin, name='superadmin_change_admin'),
    
    # ============================================================================
    # COMPANY ADMIN - Member Management
    # ============================================================================
    path('admin/company/overview/', views.admin_company_overview, name='admin_company_overview'),
    path('admin/company/members/', views.admin_company_members, name='admin_company_members'),
    path('admin/members/<uuid:member_id>/allocate/', views.admin_allocate_tokens, name='admin_allocate_tokens'),
    path('admin/members/<uuid:member_id>/toggle-status/', views.admin_toggle_member_status, name='admin_toggle_member_status'),
    
    # ============================================================================
    # PROJECTS - SIMPLIFIED (ONE PROJECT PER USER)
    # ============================================================================
    path('project/', views.get_user_project, name='get_user_project'),  # ✅ NEW: Get/Create Project 1
    path('projects/', views.ProjectListView.as_view(), name='project_list'),
    path('projects/<uuid:pk>/', views.ProjectDetailView.as_view(), name='project_detail'),
    
    # ============================================================================
    # MEMBER - Credits & Usage
    # ============================================================================
    path('credits/balance/', views.get_user_credits, name='user_credits'),
    path('credits/deduct/', views.deduct_credits, name='deduct_credits'),
    path('credits/usage-history/', views.get_usage_history, name='usage_history'),
    path('credits/transactions/', views.get_member_transactions, name='member_transactions'),
    
    # ============================================================================
    # FILE MANAGEMENT - AUTO PROJECT CREATION
    # ============================================================================
    path('files/', views.UserFilesListView.as_view(), name='user_files'),
    path('files/upload/', views.store_uploaded_file, name='store_file'),  # ✅ UPDATED
    
    # ============================================================================
    # MTO RECORDS - WITH PROJECT FILTERING
    # ============================================================================
    path('mto/', views.MTORecordListView.as_view(), name='mto_records'),
    path('mto/<uuid:pk>/', views.MTORecordDetailView.as_view(), name='mto_detail'),
    path('mto/store/', views.store_analysis_results, name='store_results'),
    
    # ============================================================================
    # QUERY HISTORY - WITH PROJECT FILTERING
    # ============================================================================
    path('queries/', views.QueryHistoryListView.as_view(), name='query_history'),
    path('queries/store/', views.store_query_history, name='store_query'),
]