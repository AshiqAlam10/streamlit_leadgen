from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.decorators import login_required, user_passes_test
from django.views.decorators.csrf import csrf_exempt
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.timezone import localtime, now
from django.http import HttpResponse, JsonResponse
from django.core.serializers.json import DjangoJSONEncoder

from .models import (
    Category, Product, Sale, SaleItem, CustomUser, ProductVariant,
    Reservation, Table, TableOrder, TableOrderItem
)
from .forms import ReservationForm, TableForm

from reportlab.lib.pagesizes import A4
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table as PDFTable, TableStyle, PageBreak
)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.units import cm

from datetime import datetime
import pandas as pd
import json
from io import BytesIO

# ---------------------------------- 
#              HELPER FUNCTIONS
# -----------------------------------
def is_admin(user):
    return user.is_authenticated and (user.is_superuser or user.is_admin)

def is_employee_or_admin(user):
    return user.is_authenticated and (user.is_superuser or user.is_admin or user.is_employee)


# ---------------------------------- 
#              LOGIN / SIGNUP VIEWS
# -----------------------------------
def login_view(request):
    if request.method == 'POST':
        username = request.POST['username']
        password = request.POST['password']
        user = authenticate(request, username=username, password=password)
        if user:
            login(request, user)
            if user.is_superuser or user.is_admin:
                return redirect('admin_dashboard')
            elif user.is_employee:
                return redirect('employee_dashboard')
            else:
                messages.error(request, 'User role not defined.')
                return redirect('login')
        else:
            messages.error(request, 'Invalid credentials.')
    return render(request, 'core/login.html')


def logout_view(request):
    logout(request)
    return redirect('login')


def signup_view(request):
    if request.method == 'POST':
        username = request.POST['username']
        password = request.POST['password']
        
        if CustomUser.objects.filter(username=username).exists():
            messages.error(request, 'Username already exists.')
            return render(request, 'core/signup.html')

        user = CustomUser.objects.create_user(
            username=username,
            password=password,
            is_admin=False,
            is_employee=True
        )
        login(request, user)
        return redirect('employee_dashboard')
    return render(request, 'core/signup.html')


# ---------------------------------- 
#              DASHBOARD VIEWS
# -----------------------------------
@login_required
@user_passes_test(is_admin)
def admin_dashboard(request):
    total_products = Product.objects.count()

    # Count distinct products that have at least one variant with stock < 5
    low_stock_products = Product.objects.filter(
        variants__stock__lt=5
    ).distinct().count()

    total_sales = Sale.objects.count()

    context = {
        'user_type': 'admin',
        'total_products': total_products,
        'low_stock_products': low_stock_products,
        'total_sales': total_sales,
    }
    return render(request, 'core/admin_dashboard.html', context)


@login_required
def employee_dashboard(request):
    # Only allow employees (not admins) to access employee dashboard
    if request.user.is_superuser or request.user.is_admin:
        return redirect('admin_dashboard')
    
    context = {
        'user_type': 'employee',
    }
    return render(request, 'core/employee_dashboard.html', context)


# ---------------------------------- 
#              POS VIEWS
# -----------------------------------

@login_required
@user_passes_test(is_employee_or_admin)
def pos_view(request):
    categories = Category.objects.all()
    # Only get active variants with stock > 0
    variants = ProductVariant.objects.select_related(
        'product__category'
    ).filter(
        is_active=True,
        product__is_active=True
    ).order_by('product__name', 'variant_name')

    context = {
        'categories': categories,
        'variants': variants,
        'user_type': 'admin' if (request.user.is_superuser or request.user.is_admin) else 'employee',
        'active_module': 'pos',  # ✅ Add this

    }
    return render(request, 'core/pos.html', context)

@login_required
@user_passes_test(is_employee_or_admin)
def checkout(request):
    if request.method != 'POST':
        messages.error(request, "Invalid checkout request.")
        return redirect('pos')

    variant_ids = request.POST.getlist('variant_id')
    if not variant_ids:
        messages.error(request, "Cart is empty.")
        return redirect('pos')

    # Count quantities for each variant
    cart = {}
    for variant_id in variant_ids:
        cart[variant_id] = cart.get(variant_id, 0) + 1

    # Create sale
    sale = Sale.objects.create(employee=request.user, total=0)
    total = 0

    try:
        for variant_id, quantity in cart.items():
            try:
                variant = ProductVariant.objects.select_related('product').get(
                    id=variant_id, 
                    is_active=True,
                    product__is_active=True
                )
                
                if variant.stock < quantity:
                    messages.error(request, f"Not enough stock for {variant.product.name} - {variant.variant_name}. Available: {variant.stock}")
                    sale.delete()
                    return redirect('pos')

                price = variant.price
                total += price * quantity

                # Create sale item
                SaleItem.objects.create(
                    sale=sale,
                    variant=variant,
                    quantity=quantity,
                    price=price
                )

                # Update stock
                variant.stock -= quantity
                variant.save()

            except ProductVariant.DoesNotExist:
                messages.error(request, "Some products are no longer available.")
                sale.delete()
                return redirect('pos')

        # Update sale total
        sale.total = total
        sale.save()

        messages.success(request, f"Sale #{sale.id} completed successfully! Total: Rs.{total}")
        return redirect('pos')

    except Exception as e:
        # If anything goes wrong, delete the sale
        sale.delete()
        messages.error(request, "An error occurred during checkout. Please try again.")
        return redirect('pos')

# ---------------------------------- 
#         INVENTORY VIEWS
# -----------------------------------

@login_required
@user_passes_test(is_employee_or_admin)
def inventory_list(request):
    products = Product.objects.prefetch_related('variants').filter(is_active=True)
    context = {
        'products': products,
        'user_type': 'admin' if (request.user.is_superuser or request.user.is_admin) else 'employee',
        'active_module': 'inventory'  # ✅ Add this line
    }
    return render(request, 'core/inventory_list.html', context)

@login_required
@user_passes_test(is_employee_or_admin)
def add_product(request):
    if request.method == 'POST':
        name = request.POST.get('name')
        category_id = request.POST.get('category')
        description = request.POST.get('description', '')
        image = request.FILES.get('image')
        
        # Variant data
        variant_names = request.POST.getlist('variant_name[]')
        variant_prices = request.POST.getlist('variant_price[]')
        variant_stocks = request.POST.getlist('variant_stock[]')

        if name and category_id and variant_names:
            try:
                category = Category.objects.get(id=category_id)
                
                # Create product
                product = Product.objects.create(
                    name=name,
                    category=category,
                    description=description,
                    image=image
                )
                
                # Create variants
                for i, variant_name in enumerate(variant_names):
                    if variant_name and i < len(variant_prices) and i < len(variant_stocks):
                        try:
                            price = float(variant_prices[i])
                            stock = int(variant_stocks[i])
                            
                            ProductVariant.objects.create(
                                product=product,
                                variant_name=variant_name,
                                price=price,
                                stock=stock
                            )
                        except (ValueError, IndexError):
                            continue
                
                messages.success(request, f"Product '{name}' with variants added successfully!")
                return redirect('inventory')
                
            except Category.DoesNotExist:
                messages.error(request, "Selected category does not exist.")
            except Exception as e:
                messages.error(request, f"Error creating product: {str(e)}")
        else:
            messages.error(request, "Product name, category, and at least one variant are required.")

    categories = Category.objects.all()
    context = {
        'user_type': 'admin' if (request.user.is_superuser or request.user.is_admin) else 'employee',
        'categories': categories,
        'active_module': 'inventory'
    }
    return render(request, 'core/add_product.html', context)


@login_required
@user_passes_test(is_employee_or_admin)
def edit_product(request, product_id):
    product = get_object_or_404(Product, id=product_id)
    categories = Category.objects.all()

    if request.method == 'POST':
        name = request.POST.get('name')
        category_id = request.POST.get('category')
        description = request.POST.get('description', '')
        new_image = request.FILES.get('image')

        # Debug: Print what we're receiving
        print(f"Received category_id: {category_id}")
        print(f"Type of category_id: {type(category_id)}")
        
        if name and category_id:
            try:
                category = Category.objects.get(id=int(category_id))

                product.name = name
                product.category = category
                product.description = description

                if new_image:
                    product.image = new_image

                # Handle variant updates
                for variant in product.variants.all():
                    # Check if variant should be removed
                    remove_key = f'remove_variant_{variant.id}'
                    if request.POST.get(remove_key):
                        variant.delete()
                        continue
                    
                    # Update variant data
                    variant_name = request.POST.get(f'variant_name_{variant.id}')
                    variant_price = request.POST.get(f'variant_price_{variant.id}')
                    variant_stock = request.POST.get(f'variant_stock_{variant.id}')
                    
                    if variant_name and variant_price is not None and variant_stock is not None:
                        variant.variant_name = variant_name
                        variant.price = float(variant_price)
                        variant.stock = int(variant_stock)
                        variant.save()
                # Add new variants
                # Handle dynamic new variant inputs
                i = 1
                while True:
                    new_name = request.POST.get(f'new_variant_name_{i}')
                    new_price = request.POST.get(f'new_variant_price_{i}')
                    new_stock = request.POST.get(f'new_variant_stock_{i}')

                    if new_name and new_price and new_stock:
                        try:
                            ProductVariant.objects.create(
                                product=product,
                                variant_name=new_name.strip(),
                                price=float(new_price),
                                stock=int(new_stock)
                            )
                        except Exception as e:
                            messages.warning(request, f"Error adding variant {new_name}: {str(e)}")
                    elif not new_name and not new_price and not new_stock:
                        break  # Stop when there's no more variant input
                    i += 1


                product.save()
                messages.success(request, f"Product “{product.name}” updated successfully!")
                return redirect('inventory')
                
            except Category.DoesNotExist:
                messages.error(request, "Selected category does not exist.")
            except ValueError as e:
                messages.error(request, f"Invalid data provided: {str(e)}")
        else:
            messages.error(request, "Product name and category are required.")

    context = {
        'product': product,
        'categories': categories,
        'user_type': 'admin' if (request.user.is_superuser or request.user.is_admin) else 'employee',
        'active_module': 'inventory'
    }
    return render(request, 'core/edit_product.html', context)

@login_required
@user_passes_test(is_employee_or_admin)
def delete_product(request, product_id):
    product = get_object_or_404(Product, id=product_id)
    product_name = product.name
    
    # Set product as inactive instead of deleting (safer for data integrity)
    product.is_active = False
    product.save()
    
    # Also set all variants as inactive
    product.variants.update(is_active=False)
    
    messages.success(request, f"Product '{product_name}' deactivated successfully!")
    return redirect('inventory')

def category_list(request):
    categories = Category.objects.all()
    return render(request, 'core/category_list.html', {'categories': categories})

def add_category(request):
    if request.method == 'POST':
        name = request.POST.get('name')
        if name:
            Category.objects.create(name=name)
            messages.success(request, 'Category added successfully!')
            return redirect('category_list')
    return render(request, 'core/add_category.html')

def edit_category(request, category_id):
    category = get_object_or_404(Category, id=category_id)
    if request.method == 'POST':
        category.name = request.POST.get('name')
        category.save()
        messages.success(request, 'Category updated!')
        return redirect('category_list')
    return render(request, 'core/edit_category.html', {'category': category})

def delete_category(request, category_id):
    category = get_object_or_404(Category, id=category_id)
    category.delete()
    messages.success(request, 'Category deleted!')
    return redirect('category_list')

# ---------------------------------- 
#         VARIANT MANAGEMENT
# -----------------------------------

@login_required
@user_passes_test(is_employee_or_admin)
def add_variant(request, product_id):
    product = get_object_or_404(Product, id=product_id)
    
    if request.method == 'POST':
        variant_name = request.POST.get('variant_name')
        price = request.POST.get('price')
        stock = request.POST.get('stock')
        sku = request.POST.get('sku')
        
        if variant_name and price and stock:
            try:
                ProductVariant.objects.create(
                    product=product,
                    variant_name=variant_name,
                    price=float(price),
                    stock=int(stock),
                    sku=sku if sku else None
                )
                messages.success(request, f"Variant '{variant_name}' added to {product.name}!")
                return redirect('inventory')
            except Exception as e:
                messages.error(request, f"Error adding variant: {str(e)}")
        else:
            messages.error(request, "All fields except SKU are required.")
    
    context = {
        'product': product,
        'user_type': 'admin' if (request.user.is_superuser or request.user.is_admin) else 'employee'
    }
    return render(request, 'core/add_variant.html', context)


# ---------------------------------- 
#         SALES VIEWS
# -----------------------------------

@login_required
@user_passes_test(is_admin)
def sales_history(request):
    sales = Sale.objects.select_related('employee').prefetch_related('items__variant').order_by('-date')
    employees = CustomUser.objects.filter(is_employee=True)

    # Filters
    employee_id = request.GET.get('employee')
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')

    if employee_id:
        sales = sales.filter(employee_id=employee_id)

    if start_date:
        start_date_obj = datetime.strptime(start_date, '%Y-%m-%d')
        sales = sales.filter(date__date__gte=start_date_obj)

    if end_date:
        end_date_obj = datetime.strptime(end_date, '%Y-%m-%d')
        sales = sales.filter(date__date__lte=end_date_obj)

    context = {
        'sales': sales,
        'employees': employees,
        'selected_employee': employee_id,
        'start_date': start_date,
        'end_date': end_date,
        'user_type': 'admin'
    }
    return render(request, 'core/sales_history.html', context)



@login_required
@user_passes_test(is_admin)
def export_sales_excel(request):
    sales = Sale.objects.select_related('employee').prefetch_related('items__variant').order_by('-date')

    # Apply filters
    employee_id = request.GET.get('employee')
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')

    if employee_id and employee_id != "None":
        sales = sales.filter(employee_id=employee_id)
    if start_date and start_date != "None":
        sales = sales.filter(date__date__gte=start_date)
    if end_date and end_date != "None":
        sales = sales.filter(date__date__lte=end_date)

    rows = []

    for sale in sales:
        # Build the items string (like your HTML display)
        items_list = []
        total = 0
        for item in sale.items.all():
            line_total = item.get_total()
            total += line_total
            items_list.append(f"{item.variant} - {item.quantity} x Rs.{item.price:.2f} = Rs.{line_total:.2f}")
        
        item_string = "\n".join(items_list)  # Use "\n" for Excel multiline cell

        rows.append({
            'Sale ID': sale.id,
            'Employee': sale.employee.username if sale.employee else "N/A",
            'Customer': sale.customer_name or "N/A",
            'Phone': sale.customer_phone or "N/A",
            'Table': f"Table {sale.table_number}" if sale.table_number else "Counter Sale",
            'Date': sale.date.strftime("%Y-%m-%d %H:%M"),
            'Total': f"Rs. {total:.2f}",
            'Items': item_string,
        })

    df = pd.DataFrame(rows)

    output = BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Sales Report')

        # Auto-adjust column widths
        for column in df.columns:
            col_width = max(df[column].astype(str).map(len).max(), len(column))
            writer.sheets['Sales Report'].column_dimensions[column[0]].width = col_width + 5

    output.seek(0)
    response = HttpResponse(output.read(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename=sales_report.xlsx'

    return response



@login_required
@user_passes_test(is_admin)
def export_sales_pdf(request):
    sales = Sale.objects.select_related('employee').prefetch_related('items__variant').order_by('-date')

    # Apply filters
    employee_id = request.GET.get('employee')
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')

    if employee_id and employee_id != "None":
        sales = sales.filter(employee_id=employee_id)
    if start_date and start_date != "None":
        sales = sales.filter(date__date__gte=start_date)
    if end_date and end_date != "None":
        sales = sales.filter(date__date__lte=end_date)

    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4,
                            rightMargin=2*cm, leftMargin=2*cm,
                            topMargin=2*cm, bottomMargin=2*cm)

    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name='TitleStyle', fontSize=16, leading=22, spaceAfter=10, alignment=1, textColor=colors.HexColor("#2E86C1")))
    styles.add(ParagraphStyle(name='MetaStyle', fontSize=10, spaceAfter=6, textColor=colors.grey))
    styles.add(ParagraphStyle(name='ItemStyle', fontSize=10, spaceAfter=4))
    styles.add(ParagraphStyle(name='Bold', fontSize=10, leading=12, spaceAfter=6, fontName="Helvetica-Bold"))

    elements = []

    # Report Title
    elements.append(Paragraph("Sales Report", styles['TitleStyle']))
    elements.append(Paragraph(f"Total Sales: {sales.count()}", styles['MetaStyle']))
    elements.append(Spacer(1, 12))

    for idx, sale in enumerate(sales):
        local_date = localtime(sale.date).strftime("%Y-%m-%d %I:%M %p")
        elements.append(Paragraph(f"Sale #{sale.id} | Date: {local_date}", styles['Bold']))
        elements.append(Paragraph(
            f"<b>Employee:</b> {sale.employee.username if sale.employee else 'N/A'} | "
            f"<b>Customer:</b> {sale.customer_name or 'N/A'} | "
            f"<b>Phone:</b> {sale.customer_phone or 'N/A'}",
            styles['ItemStyle']
        ))
        elements.append(Paragraph(
            f"<b>Table:</b> {'Table ' + str(sale.table_number) if sale.table_number else 'Counter Sale'} | "
            f"<b>Total:</b> Rs. {sale.total:.2f}",
            styles['ItemStyle']
        ))

        # Table for items
        item_data = [["Item", "Qty", "Price", "Line Total"]]
        for item in sale.items.all():
            item_data.append([
                str(item.variant),
                str(item.quantity),
                f"Rs.{item.price:.2f}",
                f"Rs.{item.get_total():.2f}"
            ])

        item_table = Table(item_data, colWidths=[7*cm, 2*cm, 3*cm, 3*cm])
        item_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#D6EAF8")),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.black),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 6),
            ('BACKGROUND', (0, 1), (-1, -1), colors.whitesmoke),
            ('GRID', (0, 0), (-1, -1), 0.3, colors.grey),
        ]))

        elements.append(item_table)
        elements.append(Spacer(1, 10))

        # Page break after every 4 sales for clarity
        if (idx + 1) % 4 == 0:
            elements.append(PageBreak())

    doc.build(elements)

    buffer.seek(0)
    return HttpResponse(buffer, content_type='application/pdf', headers={
        'Content-Disposition': 'attachment; filename=sales_report.pdf',
    })



# ----------------------------------------
#              RESERVATION VIEWS
# ----------------------------------------

from django.shortcuts import render, redirect, get_object_or_404
from .models import Reservation
from .forms import ReservationForm
from django.http import JsonResponse

def reservation_list(request):
    # Only show active reservations (not cleared/available ones)
    reservations = Reservation.objects.exclude(status='available').order_by('-date_time')
    return render(request, 'core/reservation_list.html', {'reservations': reservations})

def reservation_create(request):
    form = ReservationForm(request.POST or None)
    if form.is_valid():
        form.save()
        return redirect('reservation_list')
    return render(request, 'core/reservation_form.html', {'form': form, 'title': 'Add Reservation'})

def reservation_edit(request, pk):
    reservation = get_object_or_404(Reservation, pk=pk)
    form = ReservationForm(request.POST or None, instance=reservation)
    if form.is_valid():
        form.save()
        return redirect('reservation_list')
    return render(request, 'core/reservation_form.html', {'form': form, 'title': 'Edit Reservation'})

def reservation_delete(request, pk):
    reservation = get_object_or_404(Reservation, pk=pk)
    reservation.delete()
    return redirect('reservation_list')

def reservation_events(request):
    reservations = Reservation.objects.exclude(status='available')
    color_map = {
        'reserved': '#28a745',
        'dine_in': '#ffc107',
        'not_available': '#dc3545'
    }
    
    events = [{
        'id': res.id,
        'title': f"{res.customer_name} - Table {res.table.number}",
        'start': res.date_time.isoformat(),
        'backgroundColor': color_map.get(res.status, '#6c757d'),
        'borderColor': color_map.get(res.status, '#6c757d'),
        'textColor': '#fff'
    } for res in reservations]
    
    return JsonResponse(events, safe=False)

# ----------------------------------------
#              TABLE VIEWS
# ----------------------------------------

@login_required
@user_passes_test(is_employee_or_admin)
def tables_list(request):
    tables = Table.objects.all().order_by('number')
    return render(request, 'core/tables_list.html', {'tables': tables})

@login_required
@user_passes_test(is_employee_or_admin)
def add_table(request):
    form = TableForm(request.POST or None)
    if form.is_valid():
        form.save()
        return redirect('tables_list')
    return render(request, 'core/table_form.html', {'form': form, 'title': 'Add Table'})

@login_required
@user_passes_test(is_employee_or_admin)
def edit_table(request, table_id):
    table = get_object_or_404(Table, id=table_id)
    form = TableForm(request.POST or None, instance=table)
    if form.is_valid():
        form.save()
        return redirect('tables_list')
    return render(request, 'core/table_form.html', {'form': form, 'title': 'Edit Table'})

@login_required
@user_passes_test(is_employee_or_admin)
def delete_table(request, table_id):
    table = get_object_or_404(Table, id=table_id)
    table.delete()
    return redirect('tables_list')

# ----------------------------------------
#              TABLE POS VIEWS
# ----------------------------------------

@login_required
@user_passes_test(is_employee_or_admin)
def table_pos(request, table_id):
    table = get_object_or_404(Table, id=table_id)
    variants = ProductVariant.objects.select_related('product', 'product__category').filter(is_active=True)
    categories = Category.objects.all()

    order, _ = TableOrder.objects.get_or_create(
        table=table,
        status='active',
        defaults={'employee': request.user}
    )

    context = {
        'table': table,
        'variants': variants,
        'categories': categories,
        'order': order,
        'user_type': 'admin' if request.user.is_superuser else 'employee'
    }
    return render(request, 'core/table_pos.html', context)

@login_required
def table_checkout(request, table_id):
    table = get_object_or_404(Table, id=table_id)
    variant_id = request.POST.get('variant_id')
    variant = get_object_or_404(ProductVariant, id=variant_id)

    if variant.stock < 1:
        messages.error(request, f'Out of stock: {variant.product.name}!')
        return redirect('table_pos', table_id=table.id)

    order, _ = TableOrder.objects.get_or_create(
        table=table,
        status='active',
        defaults={'employee': request.user}
    )

    item, created = TableOrderItem.objects.get_or_create(
        order=order,
        variant=variant,
        defaults={'quantity': 1, 'price': variant.price}
    )

    if not created:
        item.quantity += 1
        item.save()
    
    variant.stock -= 1
    variant.save()

    messages.success(request, f'Added {variant.product.name} to order!')
    return redirect('table_pos', table_id=table.id)

# Update your complete_table_order view in views.py

@login_required
@user_passes_test(is_employee_or_admin)
def complete_table_order(request, table_id):
    if request.method != 'POST':
        return redirect('table_pos', table_id=table_id)
    
    table = get_object_or_404(Table, id=table_id)
    active_order = table.orders.filter(status='active').first()
    
    if not active_order or not active_order.items.exists():
        messages.error(request, 'No active order found for this table!')
        return redirect('table_pos', table_id=table_id)
    
    # Complete the order
    active_order.status = 'completed'
    active_order.completed_at = timezone.now()
    active_order.save()
    
    # Create dine_in reservation with customer info
    Reservation.objects.create(
        customer_name=active_order.customer_name or "Walk-in Customer",
        phone=active_order.customer_phone or "N/A",
        date_time=timezone.now(),
        table=table,
        status='dine_in'
    )
    
    # Create sale record
    # Create sale record with customer info
    sale = Sale.objects.create(
        employee=request.user,
        total=active_order.get_total(),
        customer_name=active_order.customer_name,
        customer_phone=active_order.customer_phone,
        table_number=table.number
    )
    
    for item in active_order.items.all():
        SaleItem.objects.create(
            sale=sale,
            variant=item.variant,
            quantity=item.quantity,
            price=item.price
        )
    
    customer_name = active_order.customer_name or "Walk-in Customer"
    messages.success(request, f'Order completed for {customer_name} at Table {table.number}! Total: Rs. {active_order.get_total():.2f}')
    return redirect('tables_list')

@login_required
@user_passes_test(is_employee_or_admin)
def cancel_table_order(request, table_id):
    if request.method != 'POST':
        return redirect('table_pos', table_id=table_id)
    
    table = get_object_or_404(Table, id=table_id)
    active_order = table.orders.filter(status='active').first()
    
    if active_order:
        # Restore stock
        for item in active_order.items.all():
            item.variant.stock += item.quantity
            item.variant.save()
        
        active_order.status = 'cancelled'
        active_order.save()
        messages.success(request, f'Table {table.number} order cancelled!')
    
    return redirect('tables_list')

@login_required
@user_passes_test(is_employee_or_admin)
def table_bill(request, table_id):
    table = get_object_or_404(Table, id=table_id)
    completed_order = table.orders.filter(status='completed').order_by('-completed_at').first()
    
    if not completed_order:
        messages.error(request, 'No completed order found for this table!')
        return redirect('tables_list')
    
    context = {
        'table': table,
        'order': completed_order,
        'items': completed_order.items.all()
    }
    return render(request, 'core/table_bill.html', context)

@login_required
@user_passes_test(is_employee_or_admin)
def clear_table(request, table_id):
    """Clear table and remove associated reservations completely"""
    if request.method != 'POST':
        return redirect('tables_list')
    
    table = get_object_or_404(Table, id=table_id)
    
    # Delete all reservations for this table (instead of just marking as available)
    deleted_count = table.reservation_set.all().delete()[0]
    
    messages.success(request, f'Table {table.number} cleared! {deleted_count} reservation(s) removed.')
    return redirect('tables_list')

# ----------------------------------------
#              AJAX ORDER MANAGEMENT
# ----------------------------------------

@login_required
@user_passes_test(is_employee_or_admin)
def update_order_item_quantity(request, item_id):
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': 'Invalid request method'})
    
    try:
        item = get_object_or_404(TableOrderItem, id=item_id)
        data = json.loads(request.body)
        change = int(data.get('change', 0))
        new_quantity = item.quantity + change
        
        if new_quantity <= 0:
            # Remove item and restore stock
            item.variant.stock += item.quantity
            item.variant.save()
            item.delete()
            return JsonResponse({'success': True, 'removed': True})
        
        # Check stock for increases
        if change > 0 and item.variant.stock < change:
            return JsonResponse({
                'success': False, 
                'error': f'Not enough stock. Only {item.variant.stock} available.'
            })
        
        # Update stock
        item.variant.stock -= change
        item.variant.save()
        
        # Update quantity
        item.quantity = new_quantity
        item.save()
        
        return JsonResponse({'success': True, 'new_quantity': new_quantity})
        
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)})

@login_required
@user_passes_test(is_employee_or_admin)
def remove_order_item(request, item_id):
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': 'Invalid request method'})
    
    try:
        item = get_object_or_404(TableOrderItem, id=item_id)
        
        # Restore stock
        item.variant.stock += item.quantity
        item.variant.save()
        
        item.delete()
        return JsonResponse({'success': True})
        
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)})
    


# -------------------------------------------------
# for customer details name phone for table order
# ------------------------------------------------

# Add this to your existing views.py

@login_required
@user_passes_test(is_employee_or_admin)
def table_pos(request, table_id):
    table = get_object_or_404(Table, id=table_id)
    variants = ProductVariant.objects.select_related('product', 'product__category').filter(is_active=True)
    categories = Category.objects.all()

    order, _ = TableOrder.objects.get_or_create(
        table=table,
        status='active',
        defaults={'employee': request.user}
    )

    # Check if customer info is missing and order has no items yet
    show_customer_modal = not order.customer_name and not order.items.exists()

    context = {
        'table': table,
        'variants': variants,
        'categories': categories,
        'order': order,
        'show_customer_modal': show_customer_modal,
        'user_type': 'admin' if request.user.is_superuser else 'employee'
    }
    return render(request, 'core/table_pos.html', context)

@login_required
@user_passes_test(is_employee_or_admin)
def update_customer_info(request, table_id):
    """AJAX endpoint to update customer information for table order"""
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': 'Invalid request method'})
    
    try:
        table = get_object_or_404(Table, id=table_id)
        order = get_object_or_404(TableOrder, table=table, status='active')
        
        data = json.loads(request.body)
        customer_name = data.get('customer_name', '').strip()
        customer_phone = data.get('customer_phone', '').strip()
        
        # Customer name is required
        if not customer_name:
            return JsonResponse({'success': False, 'error': 'Customer name is required'})
        
        # Update the order
        order.customer_name = customer_name
        order.customer_phone = customer_phone or None  # Store as None if empty
        order.save()
        
        return JsonResponse({'success': True})
        
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)})