from django.urls import path
from . import views

urlpatterns = [
    path('', views.product_list, name='product_list'),
    path('add-to-cart/<int:product_id>/', views.add_to_cart, name='add_to_cart'),
    path('cart/', views.view_cart, name='view_cart'),
    path('checkout/', views.checkout, name='checkout'),
    path('discard-cart/', views.discard_cart, name='discard_cart'),  # 👈 new line
    path('admin-orders/', views.admin_orders_view, name='admin_orders'),
    path('remove-from-cart/<int:product_id>/', views.remove_from_cart, name='remove_from_cart'),
    path('download-orders/', views.download_orders_pdf, name='download_orders'),
    path('products/pdf/', views.download_products_pdf, name='download_products_pdf'),
    path('orders/pdf/', views.download_orders_pdf, name='download_orders_pdf'),
]
