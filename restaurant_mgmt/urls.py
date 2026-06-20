from django.contrib import admin
from django.urls import path, include
from django.shortcuts import redirect
from django.conf.urls.static import static
from django.conf import settings


urlpatterns = [
    path('', lambda request: redirect('login')),  # Redirect root to login
    path('', include('core.urls')),              # Your custom URLs (including admin/dashboard/)
    path('admin/', admin.site.urls),             # Django admin (moved after core.urls)
]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)