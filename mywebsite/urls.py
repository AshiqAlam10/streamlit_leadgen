from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.contrib.auth import views as auth_views  # ✅ For built-in login/logout views
from accounts import views as accounts_views          # ✅ For custom signup view
from products import views as product_views

urlpatterns = [
    path('admin/', admin.site.urls),

    # Your app routes
    path('', include('home.urls')),
    path('products/', include('products.urls')),
    path('admin-orders/', product_views.admin_orders_view, name='admin_orders'),

    # ✅ Auth routes
    path('accounts/login/', auth_views.LoginView.as_view(template_name='accounts/login.html'), name='login'),
    path('accounts/logout/', auth_views.LogoutView.as_view(template_name='accounts/logout.html'), name='logout'),
    path('accounts/signup/', accounts_views.signup, name='signup'),
]

# ✅ Serve media files during development
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
