# core/admin.py

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.utils.html import format_html
from .models import Category, CustomUser, Product, ProductVariant, Reservation, Sale, SaleItem, Table

class CustomUserAdmin(UserAdmin):
    model = CustomUser
    list_display = ['username', 'email', 'is_admin', 'is_employee', 'is_staff']

class ProductVariantInline(admin.TabularInline):
    model = ProductVariant
    extra = 1
    fields = ['variant_name', 'price', 'stock', 'sku', 'is_active']

@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'get_variants_count', 'get_total_stock', 'is_active', 'image_preview')
    list_filter = ('category', 'is_active')
    search_fields = ('name',)
    readonly_fields = ['image_preview']
    inlines = [ProductVariantInline]
    
    def image_preview(self, obj):
        if obj.image:
            return format_html('<img src="{}" width="60" height="60" style="object-fit:cover;" />', obj.image.url)
        return "No image"
    image_preview.short_description = 'Image'
    
    def get_variants_count(self, obj):
        return obj.variants.count()
    get_variants_count.short_description = 'Variants'
    
    def get_total_stock(self, obj):
        total = obj.get_total_stock()
        if total < 5:
            return format_html('<span style="color: red; font-weight: bold;">{}</span>', total)
        return total
    get_total_stock.short_description = 'Total Stock'

@admin.register(ProductVariant)
class ProductVariantAdmin(admin.ModelAdmin):
    list_display = ('product', 'variant_name', 'price', 'stock', 'sku', 'is_active')
    list_filter = ('product__category', 'is_active')
    search_fields = ('product__name', 'variant_name', 'sku')
    list_editable = ('price', 'stock', 'is_active')
    
    def get_queryset(self, request):
        return super().get_queryset(request).select_related('product', 'product__category')

@admin.register(Sale)
class SaleAdmin(admin.ModelAdmin):
    list_display = ('id', 'employee','customer_name', 'customer_phone','date', 'total', 'get_items_count')
    list_filter = ('date', 'employee')
    readonly_fields = ('date', 'total')
    
    def get_items_count(self, obj):
        return obj.items.count()
    get_items_count.short_description = 'Items'

@admin.register(SaleItem)
class SaleItemAdmin(admin.ModelAdmin):
    list_display = ('sale', 'variant', 'quantity', 'price', 'get_total')
    list_filter = ('sale__date',)
    
    def get_total(self, obj):
        return obj.get_total()
    get_total.short_description = 'Total'

# Register remaining models
admin.site.register(CustomUser, CustomUserAdmin)
admin.site.register(Category)
admin.site.register(Table)
admin.site.register(Reservation)