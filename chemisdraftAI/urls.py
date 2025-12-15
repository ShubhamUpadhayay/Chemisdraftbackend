# chemisdraftAI/urls.py

from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from chemisdraft_core.admin import company_admin_site

urlpatterns = [
    # SuperAdmin Panel
    path('admin/', admin.site.urls),
    
    # Company Admin Panel (Separate)
    path('company-admin/', company_admin_site.urls),
    
    # API Endpoints
    path('api/', include('chemisdraft_core.urls')),
]

# Serve static files in development
if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)