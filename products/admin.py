from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html
from .models import Order, OrderItem, Product

# ----------------- Product Admin with Buttons -----------------
class ProductAdmin(admin.ModelAdmin):
    list_display = ('name', 'price')

    def changelist_view(self, request, extra_context=None):
        if not extra_context:
            extra_context = {}

        # ✅ ONLY include Products PDF button here
        extra_context['custom_buttons'] = format_html(
            '<div style="margin-bottom: 20px;">'
            '  <a class="button" href="{}" style="background:#27ae60; color:white; '
            '  padding:8px 16px; border-radius:5px; text-decoration:none; font-weight:bold;">'
            '  📄 Download Products PDF</a>'
            '</div>',
            reverse('download_products_pdf')  # ✅ dynamically resolves correct path
        )


        return super().changelist_view(request, extra_context=extra_context)


admin.site.register(Product, ProductAdmin)

# ----------------- OrderItem Inline -----------------
class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ('product', 'quantity', 'unit_price', 'subtotal')

    def unit_price(self, obj):
        return f"Rs. {obj.product.price}"
    unit_price.short_description = 'Unit Price'

    def subtotal(self, obj):
        return f"Rs. {obj.product.price * obj.quantity}"
    subtotal.short_description = 'Subtotal'

# ----------------- Order Admin -----------------
class OrderAdmin(admin.ModelAdmin):
    list_display = ('id', 'customer_name', 'created_at', 'status', 'total_price', 'view_order')
    list_filter = ('status', 'created_at')
    inlines = [OrderItemInline]

    def changelist_view(self, request, extra_context=None):
        if not extra_context:
            extra_context = {}

        # ✅ ONLY include Orders & Tracking button here
        extra_context['custom_buttons'] = format_html(
            '<div style="text-align:left; margin-bottom: 20px;">'
            '  <a class="button" href="{}" style="background:#27ae60; color:white; '
            '  padding:8px 16px; border-radius:5px; text-decoration:none; font-weight:bold;">'
            '  📦 All Orders & Tracking</a>'
            '</div>',
            '/admin-orders/'
        )

        return super().changelist_view(request, extra_context=extra_context)

    def total_price(self, obj):
        total = sum(item.product.price * item.quantity for item in obj.items.all())
        return f"Rs. {total}"
    total_price.short_description = 'Total Price'

    def view_order(self, obj):
        return format_html(
            '<a class="button" href="{}">View</a>',
            f'/admin/products/order/{obj.id}/change/'
        )
    view_order.short_description = 'Order Details'


admin.site.register(Order, OrderAdmin)
