from reportlab.pdfgen import canvas
from django.http import HttpResponse
from io import BytesIO
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from datetime import datetime


def generate_orders_pdf(orders):
    """
    Generate a PDF report for orders
    
    Args:
        orders: QuerySet of Order objects
        
    Returns:
        HttpResponse with PDF content
    """
    buffer = BytesIO()
    p = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    def draw_header(canvas, page_num, total_pages):
        """Draw page header with title and page number"""
        # Header background
        canvas.setFillColor(colors.Color(0.2, 0.4, 0.8))  # Professional blue
        canvas.rect(0, height - 80, width, 80, stroke=0, fill=1)
        
        # Title
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 24)
        canvas.drawCentredString(width / 2, height - 35, "📦 Orders Summary Report")
        
        # Date and page info
        canvas.setFont("Helvetica", 12)
        today = datetime.now().strftime('%B %d, %Y')
        canvas.drawString(50, height - 60, f"Generated on: {today}")
        canvas.drawRightString(width - 50, height - 60, f"Page {page_num} of {total_pages}")
        
        # Separator line
        canvas.setStrokeColor(colors.Color(0.8, 0.8, 0.8))
        canvas.setLineWidth(1)
        canvas.line(50, height - 90, width - 50, height - 90)

    def draw_order_card(canvas, order, y_pos):
        """Draw individual order card with improved styling"""
        card_height = 100
        card_width = width - 100
        x_start = 50
        
        # Card shadow (offset background)
        canvas.setFillColor(colors.Color(0.9, 0.9, 0.9))
        canvas.roundRect(x_start + 3, y_pos - card_height + 3, card_width, card_height, 8, stroke=0, fill=1)
        
        # Main card background
        canvas.setFillColor(colors.Color(0.98, 0.98, 0.98))
        canvas.setStrokeColor(colors.Color(0.8, 0.8, 0.8))
        canvas.setLineWidth(1)
        canvas.roundRect(x_start, y_pos - card_height, card_width, card_height, 8, stroke=1, fill=1)
        
        # Order ID strip
        canvas.setFillColor(colors.Color(0.2, 0.6, 0.2))  # Green
        canvas.roundRect(x_start, y_pos - 25, card_width, 25, 8, stroke=0, fill=1)
        
        # Order ID text
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 14)
        canvas.drawString(x_start + 15, y_pos - 18, f"Order #{order.id}")
        
        # Customer name
        canvas.setFont("Helvetica-Bold", 12)
        canvas.drawRightString(x_start + card_width - 15, y_pos - 18, order.customer_name)
        
        # Content area
        canvas.setFillColor(colors.Color(0.3, 0.3, 0.3))
        canvas.setFont("Helvetica", 11)
        
        # Address with icon
        canvas.drawString(x_start + 15, y_pos - 45, "📍")
        canvas.setFillColor(colors.black)
        canvas.drawString(x_start + 35, y_pos - 45, f"Address: {order.address}")
        
        # Date and Status on same line
        canvas.setFillColor(colors.Color(0.3, 0.3, 0.3))
        canvas.drawString(x_start + 15, y_pos - 65, "📅")
        canvas.setFillColor(colors.black)
        canvas.drawString(x_start + 35, y_pos - 65, f"Date: {order.created_at.strftime('%Y-%m-%d %H:%M')}")
        
        # Status with color coding
        status_colors = {
            'pending': colors.Color(0.9, 0.6, 0.2),
            'processing': colors.Color(0.2, 0.6, 0.9),
            'completed': colors.Color(0.2, 0.7, 0.2),
            'cancelled': colors.Color(0.9, 0.2, 0.2)
        }
        
        status_color = status_colors.get(order.status.lower(), colors.Color(0.5, 0.5, 0.5))
        
        # Status badge
        status_x = x_start + 280
        canvas.setFillColor(status_color)
        canvas.roundRect(status_x, y_pos - 72, 80, 20, 10, stroke=0, fill=1)
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 10)
        canvas.drawCentredString(status_x + 40, y_pos - 68, order.status.upper())
        
        # Total price
        canvas.setFillColor(colors.Color(0.3, 0.3, 0.3))
        canvas.setFont("Helvetica", 11)
        canvas.drawString(x_start + 15, y_pos - 85, "💰")
        canvas.setFillColor(colors.Color(0.1, 0.5, 0.1))
        canvas.setFont("Helvetica-Bold", 12)
        canvas.drawString(x_start + 35, y_pos - 85, f"Total: Rs. {order.total_price():,.2f}")
        
        return card_height + 20  # Return space used including margin

    def draw_footer(canvas, page_num):
        """Draw page footer"""
        canvas.setFillColor(colors.Color(0.8, 0.8, 0.8))
        canvas.setFont("Helvetica", 10)
        canvas.drawCentredString(width / 2, 30, f"Orders Report - Page {page_num}")
        
        # Footer line
        canvas.setStrokeColor(colors.Color(0.8, 0.8, 0.8))
        canvas.line(50, 50, width - 50, 50)

    # Calculate total pages (rough estimate)
    orders_per_page = 6  # Approximate
    total_pages = max(1, (len(orders) + orders_per_page - 1) // orders_per_page)
    
    current_page = 1
    y_position = height - 120
    
    # Draw first page header
    draw_header(p, current_page, total_pages)
    
    # Summary statistics box
    p.setFillColor(colors.Color(0.95, 0.95, 1.0))
    p.setStrokeColor(colors.Color(0.6, 0.6, 0.8))
    p.roundRect(50, y_position - 60, width - 100, 50, 8, stroke=1, fill=1)
    
    p.setFillColor(colors.Color(0.2, 0.2, 0.6))
    p.setFont("Helvetica-Bold", 12)
    p.drawString(70, y_position - 25, f"Total Orders: {len(orders)}")
    
    # Calculate total revenue
    total_revenue = sum(order.total_price() for order in orders)
    p.drawString(70, y_position - 45, f"Total Revenue: Rs. {total_revenue:,.2f}")
    
    # Recent orders indicator
    p.setFillColor(colors.Color(0.6, 0.6, 0.6))
    p.setFont("Helvetica", 10)
    p.drawRightString(width - 70, y_position - 35, "Showing all orders (newest first)")
    
    y_position -= 80
    
    # Draw orders
    for order in orders:
        space_needed = 120  # Space needed for one order card
        
        if y_position < space_needed + 80:  # Need new page
            draw_footer(p, current_page)
            p.showPage()
            current_page += 1
            draw_header(p, current_page, total_pages)
            y_position = height - 120
        
        space_used = draw_order_card(p, order, y_position)
        y_position -= space_used
    
    # Draw final footer
    draw_footer(p, current_page)
    
    p.save()
    buffer.seek(0)

    return HttpResponse(buffer, content_type='application/pdf')


def generate_single_order_pdf(order):
    """
    Generate a PDF invoice for a single order
    
    Args:
        order: Single Order object
        
    Returns:
        HttpResponse with PDF content
    """
    buffer = BytesIO()
    p = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    
    # Header
    p.setFillColor(colors.Color(0.2, 0.4, 0.8))
    p.rect(0, height - 80, width, 80, stroke=0, fill=1)
    
    p.setFillColor(colors.white)
    p.setFont("Helvetica-Bold", 24)
    p.drawCentredString(width / 2, height - 35, f"📋 Order Invoice #{order.id}")
    
    p.setFont("Helvetica", 12)
    today = datetime.now().strftime('%B %d, %Y')
    p.drawString(50, height - 60, f"Generated on: {today}")
    
    # Customer details
    y_pos = height - 120
    p.setFillColor(colors.black)
    p.setFont("Helvetica-Bold", 16)
    p.drawString(50, y_pos, "Customer Details:")
    
    y_pos -= 30
    p.setFont("Helvetica", 12)
    p.drawString(50, y_pos, f"Name: {order.customer_name}")
    y_pos -= 20
    p.drawString(50, y_pos, f"Address: {order.address}")
    y_pos -= 20
    p.drawString(50, y_pos, f"Order Date: {order.created_at.strftime('%Y-%m-%d %H:%M')}")
    y_pos -= 20
    p.drawString(50, y_pos, f"Status: {order.status}")
    
    # Order items
    y_pos -= 40
    p.setFont("Helvetica-Bold", 16)
    p.drawString(50, y_pos, "Order Items:")
    
    y_pos -= 30
    p.setFont("Helvetica-Bold", 12)
    p.drawString(50, y_pos, "Product")
    p.drawString(200, y_pos, "Quantity")
    p.drawString(300, y_pos, "Price")
    p.drawString(400, y_pos, "Subtotal")
    
    y_pos -= 20
    p.setStrokeColor(colors.black)
    p.line(50, y_pos, width - 50, y_pos)
    
    y_pos -= 20
    p.setFont("Helvetica", 11)
    
    for item in order.items.all():
        p.drawString(50, y_pos, item.product.name)
        p.drawString(200, y_pos, str(item.quantity))
        p.drawString(300, y_pos, f"Rs. {item.product.price:,.2f}")
        p.drawString(400, y_pos, f"Rs. {item.subtotal():,.2f}")
        y_pos -= 20
    
    # Total
    y_pos -= 20
    p.line(50, y_pos, width - 50, y_pos)
    y_pos -= 20
    p.setFont("Helvetica-Bold", 14)
    p.drawString(300, y_pos, f"Total: Rs. {order.total_price():,.2f}")
    
    p.save()
    buffer.seek(0)
    
    return HttpResponse(buffer, content_type='application/pdf')


def generate_product_report_pdf(products):
    """
    Generate a PDF report for products
    
    Args:
        products: QuerySet of Product objects
        
    Returns:
        HttpResponse with PDF content
    """
    buffer = BytesIO()
    p = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    
    # Header
    p.setFillColor(colors.Color(0.2, 0.4, 0.8))
    p.rect(0, height - 80, width, 80, stroke=0, fill=1)
    
    p.setFillColor(colors.white)
    p.setFont("Helvetica-Bold", 24)
    p.drawCentredString(width / 2, height - 35, "📦 Products Report")
    
    p.setFont("Helvetica", 12)
    today = datetime.now().strftime('%B %d, %Y')
    p.drawString(50, height - 60, f"Generated on: {today}")
    
    # Products table
    y_pos = height - 120
    p.setFillColor(colors.black)
    p.setFont("Helvetica-Bold", 12)
    p.drawString(50, y_pos, "Product Name")
    p.drawString(250, y_pos, "Price")
    p.drawString(350, y_pos, "Stock")
    p.drawString(450, y_pos, "Description")
    
    y_pos -= 20
    p.setStrokeColor(colors.black)
    p.line(50, y_pos, width - 50, y_pos)
    
    y_pos -= 20
    p.setFont("Helvetica", 11)
    
    for product in products:
        if y_pos < 100:  # New page if needed
            p.showPage()
            y_pos = height - 50
        
        p.drawString(50, y_pos, product.name[:25])  # Truncate long names
        p.drawString(250, y_pos, f"Rs. {product.price:,.2f}")
        p.drawString(350, y_pos, str(getattr(product, 'stock', 'N/A')))
        p.drawString(450, y_pos, (product.description or '')[:20])  # Truncate description
        y_pos -= 20
    
    p.save()
    buffer.seek(0)
    
    return HttpResponse(buffer, content_type='application/pdf')