from django.shortcuts import redirect, render, get_object_or_404
from .models import Product, Order, OrderItem
from .pdf_utils import *
from django.contrib.auth.decorators import login_required


def product_list(request):
    query = request.GET.get('q', '')  # Get search query from URL
    if query:
        products = Product.objects.filter(name__icontains=query)
    else:
        products = Product.objects.all()

    return render(request, 'products/product_list.html', {
        'products': products,
        'query': query
    })



def add_to_cart(request, product_id):
    cart = request.session.get('cart', {})
    cart[product_id] = cart.get(product_id, 0) + 1
    request.session['cart'] = cart
    return redirect('product_list')


@login_required
def view_cart(request):  # 🔒 requires login
    if request.method == 'POST':
        product_id = request.POST.get('product_id')
        quantity = request.POST.get('quantity')

        if product_id and quantity:
            try:
                quantity = int(quantity)
                cart = request.session.get('cart', {})
                if quantity > 0:
                    cart[product_id] = quantity
                else:
                    cart.pop(product_id, None)  # remove item if quantity 0
                request.session['cart'] = cart
            except ValueError:
                pass  # ignore invalid input

        return redirect('view_cart')

    cart = request.session.get('cart', {})
    cart_items = []
    total = 0

    for product_id, quantity in cart.items():
        product = get_object_or_404(Product, id=product_id)
        subtotal = product.price * quantity
        total += subtotal
        cart_items.append({
            'product': product,
            'quantity': quantity,
            'subtotal': subtotal
        })

    return render(request, 'products/cart.html', {
        'cart_items': cart_items,
        'total': total
    })

@login_required
def checkout(request):  # 🔒 requires login
    cart = request.session.get('cart', {})
    if request.method == 'POST':
        name = request.POST.get('name')
        address = request.POST.get('address')

        order = Order.objects.create(customer_name=name, address=address)

        for product_id, quantity in cart.items():
            product = get_object_or_404(Product, id=product_id)
            OrderItem.objects.create(order=order, product=product, quantity=quantity)

        request.session['cart'] = {}  # clear cart
        return render(request, 'products/order_success.html', {'order': order})

    return render(request, 'products/checkout.html')


def discard_cart(request):
    request.session['cart'] = {}  # clear the cart session
    return redirect('product_list')


def admin_orders_view(request):
    orders = Order.objects.all().order_by('-created_at')
    return render(request, 'products/order_list.html', {'orders': orders})


def remove_from_cart(request, product_id):
    cart = request.session.get('cart', {})
    if str(product_id) in cart:
        cart.pop(str(product_id))
        request.session['cart'] = cart
    return redirect('view_cart')


def download_orders_pdf(request):
    """Download all orders as PDF report"""
    orders = Order.objects.all().order_by('-created_at')
    return generate_orders_pdf(orders)


def download_single_order_pdf(request, order_id):
    """Download a single order invoice as PDF"""
    order = get_object_or_404(Order, id=order_id)
    return generate_single_order_pdf(order)


def download_products_pdf(request):
    """Download products report as PDF"""
    products = Product.objects.all()
    return generate_product_report_pdf(products)