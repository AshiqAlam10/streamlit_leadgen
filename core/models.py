from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.utils import timezone

# ===================
# USER MANAGEMENT
# ===================
class CustomUserManager(BaseUserManager):
    def create_user(self, username, email=None, password=None, **extra_fields):
        if not username:
            raise ValueError("The Username field is required")
        email = self.normalize_email(email)
        user = self.model(username=username, email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_admin', True)
        extra_fields.setdefault('is_employee', False)

        if extra_fields.get('is_superuser') is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        if extra_fields.get('is_staff') is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get('is_admin') is not True:
            raise ValueError("Superuser must have is_admin=True.")

        return self.create_user(username, email, password, **extra_fields)

class CustomUser(AbstractUser):
    is_admin = models.BooleanField(default=False)
    is_employee = models.BooleanField(default=True)

    objects = CustomUserManager()

    def __str__(self):
        return self.username

# ===================
# POS MODELS
# ===================

class Category(models.Model):
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name

class Product(models.Model):
    name = models.CharField(max_length=100)
    category = models.ForeignKey(Category, on_delete=models.CASCADE)
    # Remove price and stock from Product since variants handle this
    image = models.ImageField(upload_to='product_images/', blank=True, null=True)
    description = models.TextField(blank=True, null=True)
    is_active = models.BooleanField(default=True)
    
    def __str__(self):
        return self.name

    def get_total_stock(self):
        """Get total stock across all variants"""
        return sum(variant.stock for variant in self.variants.all())
    
    def is_low_stock(self):
        """Check if any variant has low stock"""
        return any(variant.stock < 5 for variant in self.variants.all())

class ProductVariant(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='variants')
    variant_name = models.CharField(max_length=100)  # e.g., 250ml, Medium, Large
    price = models.DecimalField(max_digits=10, decimal_places=2)
    stock = models.PositiveIntegerField(default=0)
    sku = models.CharField(max_length=50, unique=True, blank=True, null=True)  # Optional SKU
    is_active = models.BooleanField(default=True)

    class Meta:
        unique_together = ['product', 'variant_name']  # Prevent duplicate variants

    def __str__(self):
        return f"{self.product.name} - {self.variant_name}"
    
    def is_low_stock(self):
        return self.stock < 5

class Sale(models.Model):
    employee = models.ForeignKey(CustomUser, on_delete=models.SET_NULL, null=True, blank=True)
    date = models.DateTimeField(default=timezone.now)
    total = models.DecimalField(max_digits=10, decimal_places=2)
    
    # Add these fields for customer info
    customer_name = models.CharField(max_length=100, blank=True, null=True)
    customer_phone = models.CharField(max_length=15, blank=True, null=True)
    table_number = models.IntegerField(null=True, blank=True)  # For table orders

    def __str__(self):
        return f"Sale #{self.id} - Rs.{self.total}"

class SaleItem(models.Model):
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name='items')
    variant = models.ForeignKey(ProductVariant, on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField()
    price = models.DecimalField(max_digits=10, decimal_places=2)  # price per unit

    def get_total(self):
        return self.price * self.quantity

    def __str__(self):
        return f"{self.variant} x {self.quantity}"
    


class Table(models.Model):
    number = models.IntegerField(unique=True)
    capacity = models.IntegerField()

    def __str__(self):
        return f"Table {self.number} (Seats: {self.capacity})"

    def current_status(self):
        latest_reservation = self.reservation_set.order_by('-date_time').first()
        if latest_reservation:
            return latest_reservation.status
        return 'available'

    def has_active_order(self):
        return self.orders.filter(status='active').exists()
    
    def get_active_order(self):
        return self.orders.filter(status='active').first()
    

class Reservation(models.Model):
    STATUS_CHOICES = [
        ('reserved', 'Reserved'),
        ('dine_in', 'Dine In'),
        ('available', 'Available'),
        ('not_available', 'Not Available'),
    ]

    customer_name = models.CharField(max_length=100)
    phone = models.CharField(max_length=15)
    date_time = models.DateTimeField()
    table = models.ForeignKey(Table, on_delete=models.CASCADE)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='reserved')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Reservation for {self.customer_name} at {self.date_time}"



# Add these to your existing models.py

class TableOrder(models.Model):
    STATUS_CHOICES = [
        ('active', 'Active'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ]
    
    table = models.ForeignKey(Table, on_delete=models.CASCADE, related_name='orders')
    employee = models.ForeignKey(CustomUser, on_delete=models.SET_NULL, null=True, blank=True)
    customer_name = models.CharField(max_length=100, blank=True, null=True)
    customer_phone = models.CharField(max_length=15, blank=True, null=True)  # Add this field
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active')
    created_at = models.DateTimeField(default=timezone.now)
    completed_at = models.DateTimeField(null=True, blank=True)
    total = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    
    def __str__(self):
        return f"Table {self.table.number} Order #{self.id}"
    
    def get_total(self):
        return sum(item.get_total() for item in self.items.all())


        
class TableOrderItem(models.Model):
    order = models.ForeignKey(TableOrder, on_delete=models.CASCADE, related_name='items')
    variant = models.ForeignKey(ProductVariant, on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField()
    price = models.DecimalField(max_digits=10, decimal_places=2)  # price per unit
    notes = models.TextField(blank=True, null=True)  # special instructions
    
    def get_total(self):
        return self.price * self.quantity
    
    def __str__(self):
        return f"{self.variant} x {self.quantity}"
