from django.shortcuts import render
from django.contrib import messages
from .forms import ContactForm
from products.models import Product  # Import from products app

# This is rendering the 'index' page with products
def homepage(request):
    # Get featured products (you can modify this query as needed)
    products = Product.objects.all()[:8]  # Show first 6 products
    
    context = {
        'products': products,
    }
    return render(request, 'home/index.html', context)

# This is rendering the 'about' page
def about(request):
    return render(request, 'about.html')

def contact_view(request):
    if request.method == 'POST':
        form = ContactForm(request.POST)
        if form.is_valid():
            # Handle logic (e.g., save to DB or send email)
            messages.success(request, 'Thank you! Your message has been sent.')
            form = ContactForm()  # Clear form after submission
    else:
        form = ContactForm()
        
    return render(request, 'contact.html', {'form': form})