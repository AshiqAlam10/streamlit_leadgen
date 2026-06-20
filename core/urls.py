from django.urls import path
from . import views

urlpatterns = [
    # Authentication URLs
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('signup/', views.signup_view, name='signup'),
    
    # Dashboard URLs
    path('admin/dashboard/', views.admin_dashboard, name='admin_dashboard'),
    path('employee/dashboard/', views.employee_dashboard, name='employee_dashboard'),
    
    # POS URLs
    path('pos/', views.pos_view, name='pos'),
    path('checkout/', views.checkout, name='checkout'),
    
    # Inventory URLs
    path('inventory/', views.inventory_list, name='inventory'),
    path('inventory/add/', views.add_product, name='add_product'),
    path('inventory/edit/<int:product_id>/', views.edit_product, name='edit_product'),
    path('inventory/delete/<int:product_id>/', views.delete_product, name='delete_product'),
    
    # Variant URLs
    path('inventory/<int:product_id>/add-variant/', views.add_variant, name='add_variant'),

    # Sales Reporting URLS
    path('sales/history/', views.sales_history, name='sales_history'),
    path('sales/export/excel/', views.export_sales_excel, name='export_sales_excel'),
    path('sales/export/pdf/', views.export_sales_pdf, name='export_sales_pdf'),

    

    #  TABLE RESERVATION URLS
    path('reservations/', views.reservation_list, name='reservation_list'),
    path('reservations/add/', views.reservation_create, name='reservation_add'),
    path('reservations/edit/<int:pk>/', views.reservation_edit, name='reservation_edit'),
    path('reservations/delete/<int:pk>/', views.reservation_delete, name='reservation_delete'),
    path('reservations/events/', views.reservation_events, name='reservation_events'),
  
    # CATEGORIES URLS
    path('categories/', views.category_list, name='category_list'),
    path('categories/add/', views.add_category, name='add_category'),
    path('categories/edit/<int:category_id>/', views.edit_category, name='edit_category'),
    path('categories/delete/<int:category_id>/', views.delete_category, name='delete_category'),
    
    # TABLE URLs
    path('tables/', views.tables_list, name='tables_list'),
    path('tables/add/', views.add_table, name='add_table'),
    path('tables/edit/<int:table_id>/', views.edit_table, name='edit_table'),
    path('tables/delete/<int:table_id>/', views.delete_table, name='delete_table'),

    # Table POS URLs
    # Table POS URLs
    path('tables/<int:table_id>/pos/', views.table_pos, name='table_pos'),
    path('tables/<int:table_id>/checkout/', views.table_checkout, name='table_checkout'),
    path('tables/<int:table_id>/complete/', views.complete_table_order, name='complete_table_order'),
    path('tables/<int:table_id>/cancel/', views.cancel_table_order, name='cancel_table_order'),
    path('tables/<int:table_id>/customer-info/', views.update_customer_info, name='update_customer_info'),  # NEW
    path('table/<int:table_id>/bill/', views.table_bill, name='table_bill'),
    path('table/<int:table_id>/clear/', views.clear_table, name='clear_table'),

    # Order Item Management URLs (AJAX)
    path('table-order-item/<int:item_id>/update/', views.update_order_item_quantity, name='update_order_item_quantity'),
    path('table-order-item/<int:item_id>/remove/', views.remove_order_item, name='remove_order_item'),


]