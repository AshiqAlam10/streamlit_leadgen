import base64
from io import BytesIO
import math
from openpyxl.styles import Font
import streamlit as st
import dashboard
st.set_page_config(
    page_title="ALIF ERP",  # Change the title of the web page
    page_icon="💻",  # Path to the favicon file
    layout="wide",  # Optional: Change layout type (wide or centered)
)
from PIL import Image as PILImage
import pandas as pd
import payroll
import os
from openpyxl.drawing.image import Image
import shutil
from database import *
import attendance
from sales import get_filtered_sales, sales_page
from report import *  # Assuming your file is named `receipt.py`
from shopify_integration import *
import whatsapp_integration
import purchase
import os
import pandas as pd
import credit_sales
from user_auth import *
from trial_management import *
import webbrowser
# Import user authentication module
from user_auth import (
    create_users_table, 
    show_login_page, 
    logout_user, 
    has_module_access,
    show_user_management
)

# Set static folder where images will be stored
STATIC_FOLDER = "static"
os.makedirs(STATIC_FOLDER, exist_ok=True)  # Ensure the folder exists
      
import re

def clean_product_name_for_filename(product_name):
    """Convert product name to a safe filename"""
    return re.sub(r'[^a-zA-Z0-9_]', '_', product_name.strip().lower())

def save_product_image(img_data, product_name):
    """Save an RGBA image as RGB with a white background"""
    image = PILImage.open(BytesIO(img_data))

    if image.mode == "RGBA":
        white_bg = PILImage.new("RGB", image.size, (255, 255, 255))
        white_bg.paste(image, mask=image.split()[3])
        image = white_bg

    # Use the clean name function here
    safe_name = clean_product_name_for_filename(product_name)
    image_filename = f"{safe_name}.jpg"
    image_path = os.path.join(STATIC_FOLDER, image_filename)

    os.makedirs(STATIC_FOLDER, exist_ok=True)
    image.save(image_path, "JPEG", quality=95)

    return f"static/{image_filename}"


# Here's my function to generate an Excel template
# Here's my function to generate an Excel template

def generate_excel_template():
    """Generate an Excel file template for product uploads with bold header."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Product Upload"

    headers = ["Product Name", "Product Category", "Selling Price", "Cost Price", "Quantity", "Image"]
    ws.append(headers)

    # Make header font bold (default color)
    bold_font = Font(bold=True)
    for cell in ws[1]:
        cell.font = bold_font

    # Sample rows
    ws.append(["Sample Product1", "Fruits", 150.0, 100.0, 20, "sample_product1.jpg"])
    ws.append(["Sample Product2", "Fruits", 150.0, 100.0, 20, "sample_product2.jpg"])

    # Save to BytesIO
    virtual_workbook = BytesIO()
    wb.save(virtual_workbook)
    virtual_workbook.seek(0)
    return virtual_workbook


# Here's my function to process the uploaded Excel file
# Here's my function to process the uploaded Excel file
def process_excel(uploaded_file):
    df = pd.read_excel(uploaded_file, engine="openpyxl")

    for idx, row in df.iterrows():
        name = str(row["Product Name"]).strip()
        category = str(row["Product Category"]).strip()
        price = float(row["Selling Price"])
        cost_price = float(row["Cost Price"])

        # Check and correct stock
        stock = int(row["Quantity"])
        if stock < 0:
            stock = 0

        # Optional image handling
        image_path = None
        if "Image" in row and pd.notna(row["Image"]):
            original_image_filename = str(row["Image"]).strip()
            original_image_path = os.path.join(STATIC_FOLDER, original_image_filename)

            if os.path.exists(original_image_path):
                safe_name = clean_product_name_for_filename(name)
                new_image_filename = f"{safe_name}.jpg"
                new_image_path = os.path.join(STATIC_FOLDER, new_image_filename)

                if original_image_filename != new_image_filename:
                    os.rename(original_image_path, new_image_path)

                image_path = f"static/{new_image_filename}"
            else:
                st.warning(f"⚠️ Image '{original_image_filename}' not found in static folder for product '{name}'")

        _upload_branch_id = st.session_state.user.get("branch_id") if st.session_state.get("logged_in") and "user" in st.session_state else None
        add_product(name, price, cost_price, stock, category, image_path, branch_id=_upload_branch_id)

    st.success("✅ Products uploaded successfully!")


# Deleting product image from static folder
def delete_product_image(product_name):
    """Delete the product image if it exists"""
    safe_name = clean_product_name_for_filename(product_name)
    image_extensions = [".jpg", ".png"]
    for ext in image_extensions:
        image_path = os.path.join(STATIC_FOLDER, f"{safe_name}{ext}")
        if os.path.exists(image_path):
            os.remove(image_path)
            print(f"Deleted image: {image_path}")
            return True
    return False

# for showing on home page today's sales
def get_today_adjusted_sales():
    """Return today's adjusted sales (total - returns)"""
    sales = get_filtered_sales("", "", "Daily")  # Get today’s sales only

    if not sales:
        return 0

    df = pd.DataFrame(sales, columns=[
        "SALE ID", "PRODUCTS", "QUANTITY", "TOTAL PRICE",
        "PAID AMOUNT", "DUE AMOUNT", "CUSTOMER", "DATE", "SOURCE"
    ])
    df["TOTAL PRICE"] = pd.to_numeric(df["TOTAL PRICE"], errors="coerce").fillna(0)
    total_sales = df["TOTAL PRICE"].sum()

    try:
        returns = fetch_returns_from_returns_table()
        total_returns = pd.DataFrame(returns)["return_amount"].sum() if returns else 0
    except Exception:
        total_returns = 0

    adjusted_sales = total_sales - total_returns
    return adjusted_sales


# ⚠️ Low Stock Items dynamically on the home dashboard
def count_low_stock_items(threshold=5):
    """Count products with stock at or below threshold, scoped to the user's branch."""
    branch_id = None
    if st.session_state.get("logged_in") and "user" in st.session_state:
        branch_id = st.session_state.user.get("branch_id")
    products = fetch_products(branch_id=branch_id)
    low_stock_items = [p for p in products if p["stock"] is not None and p["stock"] <= threshold]
    return len(low_stock_items)


# Create a function to log activities
def log_activity(activity):
    """Log an activity with a timestamp"""
    timestamp = pd.to_datetime("now").strftime("%Y-%m-%d %H:%M:%S")
    
    # Add user information to the log if available
    if "user" in st.session_state and st.session_state.get("logged_in", False):
        username = st.session_state.user.get("username", "unknown")
        log_entry = {"timestamp": timestamp, "user": username, "action": activity}
    else:
        log_entry = {"timestamp": timestamp, "user": "system", "action": activity}
    
    if "activity_log" not in st.session_state:
        st.session_state.activity_log = []
    
    # Append the new log entry to session state
    st.session_state.activity_log.append(log_entry)
    
    # Optionally, store the log in a file
    with open("activity_log.txt", "a") as f:
        if "user" in st.session_state and st.session_state.get("logged_in", False):
            f.write(f"{timestamp} - {st.session_state.user['username']} - {activity}\n")
        else:
            f.write(f"{timestamp} - system - {activity}\n")

# Initialize users table when app starts
create_users_table()

# Initialize session state
if "page" not in st.session_state:
    st.session_state.page = "Login"  # Default page is Login

# Use the check_session function from user_auth to validate and restore session
if check_session():
    # Session is valid, page will be set to Home
    if st.session_state.page == "Login":
        st.session_state.page = "Home"

# Properly initialize cart as a dict if it's not already
if "cart" not in st.session_state or not isinstance(st.session_state.cart, dict):
    st.session_state.cart = {}
if "total" not in st.session_state:
    st.session_state.total = 0.0
if "products" not in st.session_state:
    _branch_id = st.session_state.user.get("branch_id") if st.session_state.get("logged_in") and "user" in st.session_state else None
    st.session_state.products = fetch_products(branch_id=_branch_id)
if "filtered_products" not in st.session_state:
    st.session_state.filtered_products = st.session_state.products  # Filtered products for POS
if "trigger_rerun" not in st.session_state:
    st.session_state.trigger_rerun = False  # Default val

# Load and inject CSS
css_file_path = "static/style.css"
with open(css_file_path, "r") as f:
    css = f.read()
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)

def go_to_page(page_name):
    """Navigate to a specific page with access control"""
    if page_name == "Home" and st.session_state.get("logged_in", False):
        st.session_state.page = page_name
        st.rerun()
    elif has_module_access(page_name):
        st.session_state.page = page_name
        st.rerun()
    else:
        st.error(f"Access denied. You don't have permission to access {page_name}.")

# ==================== PAGE ROUTING ====================

# Handle Login Page first
if st.session_state.page == "Login":
    show_login_page()

# User Management Page (admin only)
elif st.session_state.page == "User Management":
    # Back button to return to the homepage
    if st.button("Back to Home"):
        go_to_page("Home")
    
    # Show the user management interface
    show_user_management()


# Home Page
elif st.session_state.page == "Home" and st.session_state.get("logged_in", False):
   # Enhanced Sidebar (similar to DeFi layout)
    with st.sidebar:            
        image_path = "static/default_user.jpg"  # Change as needed
        
        # Check if image exists and convert to base64
        if os.path.exists(image_path):
            try:
                with open(image_path, "rb") as img_file:
                    img_base64 = base64.b64encode(img_file.read()).decode()
                    img_html = f'<img src="data:image/jpeg;base64,{img_base64}" style="width: 80px; height: 80px; border-radius: 50%;" alt="User">'
            except Exception as e:
                print(f"Error loading image: {e}")
                img_html = '<div style="width: 80px; height: 80px; border-radius: 50%; background: #667eea; display: flex; align-items: center; justify-content: center; color: white; font-size: 2rem;">👤</div>'
        else:
            # Use default avatar if image doesn't exist
            img_html = '<div style="width: 80px; height: 80px; border-radius: 50%; background: #667eea; display: flex; align-items: center; justify-content: center; color: white; font-size: 2rem;">👤</div>'

        # Safely access user data
        user_data = st.session_state.get('user', {})
        username = user_data.get('username', 'Unknown User')
        role = user_data.get('role', 'unknown')

        # Render custom styled user card in sidebar
        st.header("Ahmed Kapadia")
        st.sidebar.markdown(f"""
            <div style="text-align: center; padding: 0.3rem; background: rgba(255,255,255,0.07); 
                        border-radius: 25px; margin-bottom: 1.5rem; box-shadow: 0 0 5px rgba(255,255,255,0.1);">
                <div style="width: 90px; height: 90px; background: linear-gradient(45deg, #667eea, #764ba2); 
                            border-radius: 50%; margin: 0 auto 0.5rem; display: flex; align-items: center; justify-content: center;">
                    {img_html}
                </div>
                <strong style="font-size: 1.1rem;">{username}</strong><br>
                <span style="background: #28a745; color: white; padding: 4px 12px; border-radius: 12px; font-size: 0.8rem;">
                    {role.upper()}
                </span>
            </div>
        """, unsafe_allow_html=True)


        # Show trial banner for trial users
        show_trial_banner()

        # Navigation Menu
        modules = {
            
            "Credit Sales": "Credit Sales",
            "Dashboard": "Dashboard",
            "Inventory Management": "Inventory Management",
            "Sales Module": "Sales",   
            "Purchase": "Purchase",
            "POS System": "POS System",
            # "Attendance Management": "Attendance Management",
            # "Payroll": "Payroll",
            # "Shopify": "Shopify",
            "WhatsApp": "WhatsApp",
        }
        
        # Add User Management only for admin
        if st.session_state.user["role"] == "admin":
            
            modules["User Management"] = "User Management"

        for icon_name, page in modules.items():
            if page and has_module_access(page):
                if st.button(icon_name, key=f"nav_{page}", use_container_width=True):
                    go_to_page(page)
                    st.rerun()
        
        st.markdown("---")
        
        if st.button("🚪 Log out", use_container_width=True):
            logout_user()
    st.title("ALIF ERP")
    # Enhanced Quick Stats
    st.subheader("Business Analytics")
    
    # Get metrics
    total_products = len(st.session_state.products) if "products" in st.session_state else 0
    total_users = len(get_all_users())
    today_sales = get_today_adjusted_sales()
    low_stock = count_low_stock_items()
    today_sales = dashboard.get_today_sales()

    # Display metrics in a grid
    col1, col2 = st.columns(2)
    st.divider()
    col3, col4 = st.columns(2)
    
    # Inject hover style once at the top (place before the cards)
    # Inject CSS for hover effect (place before your cards)
    st.markdown("""
        <style>
            .card {
                background-color: #CAD3C8;
                padding: 20px; 
                border-radius: 15px;
                box-shadow: 0 4px 8px rgba(0,0,0,0.08);
                border: 2px solid black;
                text-align: left;
                transition: all 0.3s ease-in-out;
            }
            .card:hover {
                transform: scale(1.05);
                background-image: linear-gradient(135deg, #d4af37, #f9d976, #f5c542);
                color: #000000;             /* Optional: text color */
                cursor: pointer;
            }   
        </style>
    """, unsafe_allow_html=True)



    # Card template with hover and black border
    card_style = """
        <div class='card'>
            <strong style='font-size:20px;'>{icon} {label}</strong><br>
            <span style='font-size:24px; font-weight:bold; color:{value_color};'>
                {value}
            </span><br>
            <small><em>{note}</em></small>
        </div>
    """

    with col1:
        st.markdown(card_style.format(
            icon="📦", label="Products",
            value=f"{total_products:,}", note="Active inventory",
            value_color="#000000"
        ), unsafe_allow_html=True)

    with col2:
        st.markdown(card_style.format(
            icon="👥", label="Team Members",
            value=total_users, note="System users",
            value_color="#000000"
        ), unsafe_allow_html=True)

    with col3:
        st.markdown(card_style.format(
            icon="💰", label="Today's Sales",
            value=f"Rs {today_sales:,.0f}", note="Daily performance",
            value_color="#007E33"  # Green
        ), unsafe_allow_html=True)

    with col4:
        st.markdown(card_style.format(
            icon="⚠️", label="Stock Alerts",
            value=low_stock, note="Items need attention",
            value_color="#D32F2F"  # Red
        ), unsafe_allow_html=True)


# Dashboard Page
elif st.session_state.page == "Dashboard":
    try:
        dashboard.show_dashboard()  # Call the dashboard function
    except Exception as e:
        st.error(f"Error loading Dashboard: {str(e)}")

# POS System Page
elif st.session_state.page == "POS System":
    try:
        # Add your POS system function call here
        # pos.pos_page()  # Uncomment when you have the POS module
        pass
    except Exception as e:
        st.error(f"Error loading POS System: {str(e)}")

# Inventory Management Page
elif st.session_state.page == "Inventory Management":
    try:
        # Add your inventory function call here
        # inventory.inventory_page()  # Uncomment when you have the inventory module
        pass
    except Exception as e:
        st.error(f"Error loading Inventory Management: {str(e)}")

# Sales Module Page
elif st.session_state.page == "Sales":
    try:
        sales_page()
    except Exception as e:
        st.error(f"Error loading Sales Module: {str(e)}")

# Credit Sales Page
elif st.session_state.page == "Credit Sales":
    try:
        credit_sales.credit_sales_page()
    except Exception as e:
        st.error(f"Error loading Credit Sales: {str(e)}")

# Purchase Module Page
elif st.session_state.page == "Purchase":
    try:
        purchase.purchase_page()  # Call the purchase page function
    except Exception as e:
        st.error(f"Error loading Purchase Module: {str(e)}")


# Attendance Management Page
elif st.session_state.page == "Attendance Management":
    try:
        attendance.attendance_page()  # This will display the attendance interface
    except Exception as e:
        st.error(f"Error loading Attendance Management: {str(e)}")

# Payroll Management Page
elif st.session_state.page == "Payroll":
    try:
        payroll.payroll_page()  # Call the payroll function
    except Exception as e:
        st.error(f"Error loading Payroll module: {str(e)}")

# Shopify Integration Page
elif st.session_state.page == "Shopify":
    # Initialize session state for credentials
    if "shop_url" not in st.session_state:
        st.session_state.shop_url = ""
    if "access_token" not in st.session_state:
        st.session_state.access_token = ""
    if "shopify_credentials_saved" not in st.session_state:
        st.session_state.shopify_credentials_saved = False  # Track if credentials are saved

    # If credentials are not saved, show input fields
    if not st.session_state.shopify_credentials_saved:
        if st.button("Back to Home"):
            st.session_state.page = "Home"
            st.rerun()
        st.subheader("Enter Shopify Credentials")
        shop_url = st.text_input("Shopify Shop URL", value=st.session_state.shop_url)
        access_token = st.text_input("Shopify Access Token", type="password", value=st.session_state.access_token)

        if st.button("Save Credentials"):
            st.session_state.shop_url = shop_url
            st.session_state.access_token = access_token
            st.session_state.shopify_credentials_saved = True
            st.session_state.page = "Shopify"  # ✅ force it to stay on Shopify
            st.success("Credentials saved successfully!")
            st.rerun()


    # Show sync buttons only if credentials are saved
    if st.session_state.shopify_credentials_saved:
        col1, col2 = st.columns(2)
        
        with col1:
            # Sync from Shopify
            if st.button("🔄 Sync from Shopify"):
                try:
                    result = fetch_and_update_products()  # Sync products from Shopify
                    st.success(result)  # Display success message
                    log_activity("Synced products from Shopify")
                except Exception as e:
                    st.error(f"Error syncing from Shopify: {str(e)}")

        with col2:
            # Sync to Shopify
            if st.button("📤 Sync to Shopify"):
                try:
                    result = update_shopify_inventory()  # Sync inventory to Shopify
                    st.success(result)  # Display success message
                    log_activity("Synced inventory to Shopify")
                except Exception as e:
                    st.error(f"Error syncing to Shopify: {str(e)}")

# WhatsApp Integration Page
elif st.session_state.page == "WhatsApp":
    try:
        whatsapp_integration.whatsapp_page()  # Call the WhatsApp page function
    except Exception as e:
        st.error(f"Error loading WhatsApp Integration: {str(e)}")

# Fallback for unknown pages
else:
    st.error(f"Unknown page: {st.session_state.page}")
    if st.button("🏠 Return to Home"):
        go_to_page("Home")
        st.rerun()

# Ensure user is logged in for all other pages (except Login)
if st.session_state.page != "Login" and not st.session_state.get("logged_in", False):
    st.session_state.page = "Login"
    st.rerun()  # Redirect to login page if not logged in

# Function to discard cart
def discard_cart():
    st.session_state.cart.clear()
    st.session_state.total = 0.0
    st.success("Cart discarded successfully!")
    st.rerun()

# Function to update product quantity in the cart
# Function to update product quantity in the cart
# FIXED: Update cart function with immediate response
def update_cart(product_id, new_quantity):
    """Update product quantity in cart - fixed version"""
    
    # Initialize session state if needed
    if 'cart' not in st.session_state:
        st.session_state.cart = {}
    if 'total' not in st.session_state:
        st.session_state.total = 0.0
    
    # Find product in filtered products
    product = next((p for p in st.session_state.filtered_products if p["id"] == product_id), None)
    if not product:
        st.error(f"Product with ID {product_id} not found.")
        return
    
    # Remove old quantity from total
    if product_id in st.session_state.cart:
        old_qty = st.session_state.cart[product_id]["quantity"]
        st.session_state.total -= float(st.session_state.cart[product_id]["price"]) * old_qty
    
    if new_quantity > 0:
        # Update or add item
        st.session_state.cart[product_id] = {
            "name": product["name"],
            "price": float(product["price"]),
            "quantity": new_quantity
        }
        # Add new quantity to total
        st.session_state.total += float(product["price"]) * new_quantity
    else:
        # Remove item if quantity is 0
        if product_id in st.session_state.cart:
            del st.session_state.cart[product_id]
    
    # Force immediate UI update
    st.rerun()

# Function to remove an item from the cart
# Function to remove an item from the cart
def remove_item_from_cart(product_id):
    """Remove item from cart and update total."""
    if product_id in st.session_state.cart:
        # Deduct the item price from the total before removal
        item_price = float(st.session_state.cart[product_id]["price"]) * st.session_state.cart[product_id]["quantity"]
        st.session_state.total -= item_price
        
        # Remove the item from the cart
        del st.session_state.cart[product_id]
        
        # Optionally, provide a success message
        st.success(f"Removed {st.session_state.cart.get(product_id, {}).get('name', 'item')} from cart.")
    else:
        # Item not found in the cart
        st.warning("Item not found in cart.")


# FIXED: Add product by barcode function - prevents double-click issue
def add_product_by_barcode(barcode_data):
    """Add product to cart by barcode - correctly handles leading zeros"""
    try:
        # Clean and validate barcode
        barcode_clean = str(barcode_data).strip()
        if not barcode_clean or not barcode_clean.isdigit():
            st.error("❌ Invalid barcode format - must contain only digits")
            return False

        # Directly use the full cleaned barcode as-is (do NOT strip zeros)
        product = get_product_by_barcode(barcode_clean)

        if not product:
            st.error(f"❌ Product not found for barcode: {barcode_clean}")
            return False

        # Check stock
        if product['stock'] <= 0:
            st.error(f"❌ {product['name']} is out of stock")
            return False

        # Check cart quantity vs available stock
        current_qty = st.session_state.cart.get(product["id"], {}).get("quantity", 0)
        if current_qty >= product['stock']:
            st.warning(f"⚠️ Maximum stock ({product['stock']}) already in cart for {product['name']}")
            return False

        # Add to cart
        add_to_cart_optimized(product["id"], product, 1)
        st.success(f"✅ {product['name']} added to cart! (Qty: {current_qty + 1})")
        return True

    except Exception as e:
        st.error(f"❌ Error processing barcode: {str(e)}")
        return False



# FIXED: Add to cart function with immediate UI update
def add_to_cart_optimized(product_id, product, quantity_to_add):
    """Optimized function to add/update cart items with immediate UI update"""
    
    # Ensure cart and total are initialized
    if 'cart' not in st.session_state:
        st.session_state.cart = {}
    if 'total' not in st.session_state:
        st.session_state.total = 0.0
    
    if product_id in st.session_state.cart:
        # Update existing item
        old_qty = st.session_state.cart[product_id]["quantity"]
        new_qty = old_qty + quantity_to_add
        
        # Remove old total and add new total
        st.session_state.total -= float(st.session_state.cart[product_id]["price"]) * old_qty
        st.session_state.cart[product_id]["quantity"] = new_qty
        st.session_state.total += float(product["price"]) * new_qty
    else:
        # Add new item
        st.session_state.cart[product_id] = {
            "name": product["name"],
            "price": float(product["price"]),
            "quantity": quantity_to_add
        }
        st.session_state.total += float(product["price"]) * quantity_to_add
    
    # Force immediate UI update
    st.rerun()


# Optimized barcode scanner with auto-add functionality
# Optimized barcode scanner with auto-add functionality
# PERFECT BARCODE SCANNER - Auto-select and overwrite behavior
def scan_barcode_auto_aggressive():
    """Perfect barcode scanner with auto-select behavior like real scanners"""
    # st.title("🔍 Professional Barcode Scanner")
    
    # Use session state to store the last barcode and processing state
    if 'last_barcode' not in st.session_state:
        st.session_state.last_barcode = ""
    if 'scanner_ready' not in st.session_state:
        st.session_state.scanner_ready = True
    
    # Add JavaScript for auto-select behavior
    auto_select_js = """
    <script>
    function setupBarcodeScanner() {
        // Find the barcode input field
        const inputs = window.parent.document.querySelectorAll('input[type="text"]');
        let barcodeInput = null;
        
        // Find our specific input by placeholder text
        inputs.forEach(input => {
            if (input.placeholder && input.placeholder.includes('Click here and scan')) {
                barcodeInput = input;
            }
        });
        
        if (barcodeInput) {
            // Auto-select all text when field gets focus
            barcodeInput.addEventListener('focus', function() {
                setTimeout(() => {
                    this.select();
                }, 10);
            });
            
            // Auto-select all text when field is clicked
            barcodeInput.addEventListener('click', function() {
                setTimeout(() => {
                    this.select();
                }, 10);
            });
            
            // Auto-select when any key is pressed (simulates Ctrl+A)
            barcodeInput.addEventListener('keydown', function(e) {
                // For most keys (except navigation keys), select all first
                if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End'].includes(e.key)) {
                    setTimeout(() => {
                        this.select();
                    }, 1);
                }
            });
            
            // Auto-select periodically to maintain selection
            setInterval(() => {
                if (document.activeElement === barcodeInput && barcodeInput.value.length > 0) {
                    barcodeInput.select();
                }
            }, 500);
        }
    }
    
    // Run setup after a short delay
    setTimeout(setupBarcodeScanner, 100);
    // Run again after page updates
    setTimeout(setupBarcodeScanner, 1000);
    </script>
    """
    
    # Inject the JavaScript
    st.html(auto_select_js)
    
    # Create the scanner interface
    col1, col2 = st.columns([3, 1])
    
    with col1:
        # Enhanced barcode input with better styling
        barcode_input = st.text_input(
            "🔍 **Barcode Scanner Field**",
            key="simple_barcode_input",
            placeholder="Click here and scan/type barcode...",
            help="Click in this field, then scan. Each new scan will overwrite the previous one.",
            label_visibility="visible"
        )
    
    with col2:
        st.write("")  # Spacing
        auto_add = st.checkbox("🚀 Auto-add to cart", value=True, help="Automatically add product when barcode is scanned")
        
        # Reset button
        if st.button("🔄 Reset Scanner", help="Clear the scanner field"):
            st.session_state.simple_barcode_input = ""
            st.session_state.last_barcode = ""
            st.rerun()
    
    # Show scanner status
    if barcode_input:
        if len(barcode_input.strip()) < 8:
            st.info(f"📊 Scanning... ({len(barcode_input.strip())} digits) - Keep scanning...")
        else:
            st.success(f"✅ Barcode captured: **{barcode_input.strip()}** ({len(barcode_input.strip())} digits)")
    else:
        st.info("🎯 **Ready to scan!** Click in the field above and scan your barcode.")
    
    # Process barcode when it changes and is complete
    if barcode_input and len(barcode_input.strip()) >= 8:
        barcode_clean = barcode_input.strip()
        
        # Check if this is a new barcode (prevent duplicate processing)
        if barcode_clean != st.session_state.last_barcode:
            st.session_state.last_barcode = barcode_clean
            
            if auto_add:
                # Automatically add to cart
                with st.spinner(f"🔍 Processing barcode: {barcode_clean}"):
                    # Pad with zeros to make it 13 digits (standard barcode length)
                    padded_barcode = barcode_clean.zfill(13)
                    success = add_product_by_barcode(padded_barcode)
                    
                    if success:
                        st.success("✅ **Product added to cart!**")
                        st.balloons()
                        
                        # Clear the input and prepare for next scan
                        st.session_state.simple_barcode_input = ""
                        st.session_state.last_barcode = ""
                        
                        # Small delay then refresh to reset the field
                        import time
                        time.sleep(0.5)
                        st.rerun()
                    else:
                        st.error("❌ **Could not add product.** Check barcode or stock availability.")
                        # Keep the barcode in field for manual review
            else:
                # Manual mode - show add button
                st.info(f"📋 Barcode ready: **{barcode_clean}**")
                if st.button("➕ **Add to Cart**", type="primary"):
                    padded_barcode = barcode_clean.zfill(13)
                    success = add_product_by_barcode(padded_barcode)
                    if success:
                        st.success("✅ **Product added to cart!**")
                        st.session_state.simple_barcode_input = ""
                        st.session_state.last_barcode = ""
                        st.rerun()



# POS System Page
# POS System Page
if st.session_state.page == 'POS System':
    st.title("POS System")

    if st.button("Back to Home"):
        go_to_page("Home")

    if st.button("Discard Cart"):
        discard_cart()

    col1, col2 = st.columns([3, 2])

    # LEFT COLUMN - Cart and Checkout
    with col1:
        st.header("🛒 Your Cart")

        if st.session_state.cart:
            cart_data = [
                {
                    "Item": f"**{item['name']}**",
                    "Price": f"**Rs.{item['price']:.2f}**",
                    "Quantity": f"**{item['quantity']}**",
                    "Subtotal": f"**Rs.{item['price'] * item['quantity']:.2f}**",
                }
                for item in st.session_state.cart.values()
            ]
            cart_df = pd.DataFrame(cart_data)
            st.table(cart_df)

            # Quantity adjustment and removal
            st.subheader("🛠️ Manage Cart Item")

            cart_product_ids = list(st.session_state.cart.keys())
            product_name_map = {pid: st.session_state.cart[pid]["name"] for pid in cart_product_ids}

            if cart_product_ids:
                col1_, col2_ = st.columns([2, 1])
                with col1_:
                    selected_pid = st.selectbox("Select Product:", options=cart_product_ids, format_func=lambda x: product_name_map[x])
                selected_item = st.session_state.cart[selected_pid]
                product = next((p for p in st.session_state.filtered_products if p["id"] == selected_pid), None)

                if product:
                    with col2_:
                        new_quantity = st.number_input(
                            "Qty",
                            min_value=0,
                            max_value=product["stock"],
                            value=selected_item["quantity"],
                            step=1,
                            key="unified_quantity_input"
                        )
                    
                    if new_quantity != selected_item["quantity"]:
                        update_cart(selected_pid, new_quantity)
                        st.success(f"Quantity updated for {selected_item['name']}.")

                    if st.button("🗑️ Remove Selected Item"):
                        remove_item_from_cart(selected_pid)
                        st.rerun()

            st.write(f"**Total:** Rs.{st.session_state.total:.2f}")

            # Checkout section remains the same as your original code
            st.header("Checkout")
            with st.container():
                # Customer Information
                st.subheader("👤 Customer Information")
                customer_name = st.text_input("Enter Customer Name:", key="customer_name_input", max_chars=25)
                if not customer_name:
                    customer_name = "Walk-in customer"
                    st.info("ℹ️ No customer entered. Defaulting to 'Walk-in customer'.")
                _pos_branch_id = st.session_state.user.get("branch_id") if st.session_state.get("logged_in") and "user" in st.session_state else None
                customer_id = get_or_create_customer(customer_name, _pos_branch_id)

                # Discount Section  
                st.subheader("Discount Section")
                discount_type = st.selectbox("Select Discount Type:", ["Percentage (%)", "Amount (Rs)"], key="discount_type")
                if discount_type == "Percentage (%)":
                    discount_percentage = st.number_input("Enter Discount %", 0, 100, 0, 1, key="discount_input")
                    discount_amount = (st.session_state.total * discount_percentage) / 100
                else:
                    discount_amount = st.number_input("Enter Discount Amount (Rs.)", min_value=0.0, value=0.0, step=10.0, key="flat_discount_input")

                final_total = st.session_state.total - discount_amount
                if final_total < 0:
                    final_total = 0.0

                st.markdown(f"""
                        **Discount Given:** Rs.{discount_amount:.2f}  
                        <span style='font-size:24px; font-weight:bold; color:#5a9c17;'>Final Total After Discount: Rs.{final_total:.2f}</span>
                        """, unsafe_allow_html=True)

                # Payment Section
                st.subheader("Payment Section")
                st.session_state.amount_paid = st.number_input(
                    "Enter Amount Paid:",
                    min_value=0.0,
                    format="%.2f",
                    step=10.0,
                    key="amount_paid_input_main"
                )

                balance = st.session_state.amount_paid - final_total
                if st.session_state.amount_paid > 0:
                    if balance >= 0:
                        st.success(f"✅ Balance to return: Rs.{balance:.2f}")
                    else:
                        st.warning(f"⚠️ Customer still needs to pay Rs.{abs(balance):.2f}")

                # Checkout Button
                checkout_disabled = st.session_state.amount_paid == 0.0 or not customer_name
                if st.button("Checkout✅", disabled=checkout_disabled):
                    log_activity(f"Sale Made: Final Amount = Rs.{final_total:.2f} (Discount: Rs.{discount_amount:.2f})")
                    cart_items = []
                    _checkout_branch = st.session_state.user.get("branch_id") if st.session_state.get("logged_in") and "user" in st.session_state else None
                    updated_products = fetch_products(branch_id=_checkout_branch)
                    sale_cart = []
                    stock_error = False

                    for product_id, item in st.session_state.cart.items():
                        product = next((p for p in updated_products if p["id"] == product_id), None)
                        if product and product["stock"] >= item["quantity"]:
                            sale_cart.append({
                                "product_id": product_id,
                                "quantity": item["quantity"],
                                "sale_price": item["price"]
                            })
                            cart_items.append({
                                "name": item["name"],
                                "quantity": item["quantity"],
                                "price": item["price"]
                            })
                        else:
                            st.error(f"❌ Insufficient stock for {item['name']}.")
                            stock_error = True

                    if stock_error:
                        st.warning("⚠️ Please fix stock issues before checkout.")
                    else:
                        _sale_branch_id = st.session_state.user.get("branch_id") if st.session_state.get("logged_in") and "user" in st.session_state else None
                        success = record_pos_sale(sale_cart, customer_id, st.session_state.amount_paid, branch_id=_sale_branch_id)
                        if success:
                            for item in sale_cart:
                                product = next((p for p in updated_products if p["id"] == item["product_id"]), None)
                                if product:
                                    update_stock(item["product_id"], product["stock"] - item["quantity"])
                            paid = float(st.session_state.amount_paid)
                            st.session_state.receipt_html = generate_receipt(cart_items, final_total, paid)
                            st.session_state.receipt_cart = cart_items
                            st.session_state.receipt_total = final_total
                            st.session_state.receipt_paid = paid
                            st.session_state.cart.clear()
                            st.session_state.total = 0.0
                            st.success("✅ Checkout successful!")
                        else:
                            st.error("❌ Failed to record sale. Please try again.")

            if st.session_state.get("receipt_html"):
                show_receipt(
                    st.session_state.receipt_html,
                    cart_items=st.session_state.get("receipt_cart", []),
                    total=st.session_state.get("receipt_total", 0),
                    amount_paid=st.session_state.get("receipt_paid", 0),
                )
                del st.session_state["receipt_html"]
                st.session_state.pop("receipt_cart", None)
                st.session_state.pop("receipt_total", None)
                st.session_state.pop("receipt_paid", None)


    # --- RIGHT COLUMN: Products ---
    # --- RIGHT COLUMN: Products ---
  # RIGHT COLUMN - Products
    with col2:
        st.header("🛂 Available Products")
        
        # Add Barcode Scanner at the top
        scan_barcode_auto_aggressive()
        
        st.divider()  # Visual separator
        
        # Category selection
        # Horizontal row with Category and Search
        category_col, search_col = st.columns([1, 2])

        with category_col:
            category_options = ["All"] + [c["name"] for c in fetch_categories_from_db()]
            selected_category = st.selectbox("Select Category", category_options, label_visibility="collapsed")
            st.caption("Category")

        with search_col:
            search_query = st.text_input("🔍 Search Product by Name", label_visibility="collapsed")
            st.caption("Search")

        # Stock filter below
        stock_filter = st.radio("Filter by Stock Level", ["All", "Low Stock (Less than 5)"])


        # Fetch and filter products
        all_products = fetch_products(selected_category if selected_category != "All" else None)
        filtered_by_stock = [p for p in all_products if p['stock'] < 5] if stock_filter == "Low Stock (Less than 5)" else all_products
        st.session_state.filtered_products = [
            p for p in filtered_by_stock if search_query.lower() in p['name'].lower()
        ] if search_query else filtered_by_stock

        def image_button(image_path, label, key):
            """Simulate image button using base64 and st.button"""
            if os.path.exists(image_path):
                with open(image_path, "rb") as img_file:
                    img_bytes = img_file.read()
                    encoded = base64.b64encode(img_bytes).decode()

                custom_button = f"""
                    <button style="border: none; background: none; padding: 0;" type="submit">
                        <img src="data:image/jpeg;base64,{encoded}"
                            alt="{label}"
                            style="width:100px; height:100px; object-fit:cover; border-radius:10px;" />
                    </button>
                """
                clicked = st.button(label="", key=key)
                st.markdown(custom_button, unsafe_allow_html=True)
                return clicked
            else:
                st.error(f"Image not found: {image_path}")
                return False

        # Display filtered products
        if st.session_state.filtered_products:
            rows = [
                st.session_state.filtered_products[i:i + 4]
                for i in range(0, len(st.session_state.filtered_products), 4)
            ]
            for row in rows:
                columns = st.columns(len(row))
                for product, col in zip(row, columns):
                    with col:
                        image_filename = f"static/{clean_product_name_for_filename(product['name'])}.jpg"
                        fallback_image_filename = image_filename  # Since you're already sanitizing it

                        image_path = image_filename if os.path.exists(image_filename) else fallback_image_filename

                        clicked = image_button(image_path, product['name'], key=f"img_btn_{product['id']}")
                        if clicked:
                            if product['stock'] > 0:
                                update_cart(product["id"], 1)
                                st.success(f"{product['name']} added to cart!")
                            else:
                                st.warning(f"Out of stock for {product['name']}")

                        st.markdown(f"**{product['name']}**")
                        # st.write(f"Price: Rs.{float(product['price']):.2f}")
                        # st.write(f"Stock Available: {product['stock']}")
        else:
            st.warning("No products match your filters or search.")



# Inventory Management Page
elif st.session_state.page == "Inventory Management":
    st.title("Inventory Management")
    if st.button("Back to Home"):
        go_to_page("Home")
        
    st.sidebar.title("ALIF ERP")
    sub_menu = st.sidebar.selectbox("Select Submenu", ["All Products", "Add a Product", "Update a Product",
                                                        "Delete a Product", "Add a Category", "Bulk Upload Products"])

    # If the user is admin, proceed with the bulk upload process
    if sub_menu == "Bulk Upload Products":
        st.header("🖼️ Step 1: Upload Product Images")
        if st.session_state.user['role'] != 'admin':
            st.warning("❌ You do not have permission to upload images or Excel files.")
            st.stop()


        st.warning("Upload product images first. These images must match the filenames listed in the Excel file.")
        uploaded_images = st.file_uploader("Upload Images", type=["jpg", "jpeg", "png"], accept_multiple_files=True)

        if uploaded_images:
            os.makedirs(STATIC_FOLDER, exist_ok=True)
            for img in uploaded_images:
                with open(os.path.join(STATIC_FOLDER, img.name), "wb") as f:
                    f.write(img.read())
            st.success(f"✅ {len(uploaded_images)} images saved to static folder")

        st.divider()
        st.header("📊 Step 2: Upload Excel File")

        # Download template button
        template_file = generate_excel_template()
        st.download_button(
            label="📥 Download Excel Template",
            data=template_file,
            file_name="product_template.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )

        # Upload Excel file (only enabled after image upload is complete or skipped)
        uploaded_file = st.file_uploader("Upload Excel File with Product Data", type=["xlsx"])

        if uploaded_file:
            # Step 3: Show process button only when Excel is uploaded
            if st.button("🚀 Process Bulk Upload"):
                process_excel(uploaded_file)





    # Enhanced Update Product with Barcode Download

    if sub_menu == "Update a Product":
        st.header("Update a Product")
        if st.session_state.user['role'] != 'admin':
            st.warning("❌ You do not have permission to update products.")
            st.stop()
            
        if "success_message" in st.session_state:
            st.success(st.session_state["success_message"])
            del st.session_state["success_message"]

        if len(st.session_state.products) == 0:
            st.warning("No products available for updating.")
        else:
            product_names = [product["name"] for product in st.session_state.products]
            selected_product_name = st.selectbox("Select Product to Update", product_names)

            product_to_update = next((product for product in st.session_state.products if product["name"] == selected_product_name), None)

            if product_to_update:
                st.subheader(f"Updating: {product_to_update['name']}")

                # Use Columns for Grid Layout
                col1, col2 = st.columns(2)

                with col1:
                    st.write(f"**Current Details:**")
                    st.write(f"- **Name:** {product_to_update['name']}")
                    st.write(f"- **Selling Price:** Rs.{float(product_to_update['price']):.2f}")
                    st.write(f"- **Cost Price:** Rs.{float(product_to_update['cost_price']):.2f}")
                    st.write(f"- **Stock:** {product_to_update['stock']}")
                    st.write(f"- **Category:** {product_to_update['category']}")

                with col2:
                    # Show Current Product Image
                    image_filename = f"static/{clean_product_name_for_filename(product_to_update['name'])}.jpg"
                    current_image_path = image_filename

                    if os.path.exists(current_image_path):
                        st.image(current_image_path, width=200, caption="Current Image")
                    else:
                        st.warning("No image found for this product.")

                # NEW: Barcode Section
                st.subheader("📊 Product Barcode")
                barcode_col1, barcode_col2 = st.columns([2, 1])
                
                with barcode_col1:
                    # Check if barcode exists
                    barcode_path = getattr(product_to_update, 'barcode_url', None) or f"barcodes/{clean_product_name_for_filename(product_to_update['name'])}_barcode.png"
                    
                    if os.path.exists(barcode_path):
                        st.image(barcode_path, width=300, caption=f"Barcode for {product_to_update['name']}")
                        
                        # Download barcode button
                        with open(barcode_path, "rb") as barcode_file:
                            st.download_button(
                                label="📥 Download Barcode",
                                data=barcode_file,
                                file_name=f"{clean_product_name_for_filename(product_to_update['name'])}_barcode.png",
                                mime="image/png",
                                key=f"download_barcode_{product_to_update['id']}"
                            )
                    else:
                        st.warning("⚠️ No barcode found for this product.")
                
                with barcode_col2:
                    # Regenerate barcode button
                    if st.button("🔄 Regenerate Barcode", key=f"regen_barcode_{product_to_update['id']}"):
                        success = regenerate_product_barcode(product_to_update["id"], product_to_update['name'])
                        if success:
                            st.success("✅ Barcode regenerated successfully!")
                            st.rerun()
                        else:
                            st.error("❌ Failed to regenerate barcode.")

                # Second Row (New Image Upload + Product Fields)
                col3, col4 = st.columns(2)

                with col3:
                    uploaded_image = st.file_uploader("Upload New Image", type=["jpg", "png", "jpeg"])

                with col4:
                    new_name = st.text_input("New Product Name", value=product_to_update["name"])
                    new_price = st.number_input("New Selling Price", min_value=0.01, step=0.01, 
                            value=float(product_to_update["price"]) if product_to_update["price"] else 0.01)

                    new_cost_price = st.number_input("New Cost Price", min_value=0.01, step=0.01, 
                                value=float(product_to_update["cost_price"]) if product_to_update["cost_price"] else 0.01)

                    new_stock = st.number_input(
    "New Stock Quantity", 
    min_value=0, 
    step=1, 
    value=max(0, product_to_update["stock"])
)


                # Third Row (Category & Update Button)
                col5, col6 = st.columns(2)

                with col5:
                    # Fetch all categories
                    categories = fetch_categories_from_db()
                    category_names = [category["name"] for category in categories]
                    selected_category_name = st.selectbox("Select New Category", category_names, 
                                                        index=category_names.index(product_to_update["category"]) if product_to_update["category"] in category_names else 0)

                with col6:
                    if st.button("Update Product"):
                        if new_name.strip():
                            old_name = product_to_update["name"].strip()
                            new_name_cleaned = new_name.strip()

                            # Handle image renaming logic (same as original)
                            old_image_filename = clean_product_name_for_filename(old_name) + ".jpg"
                            new_image_filename = clean_product_name_for_filename(new_name_cleaned) + ".jpg"

                            old_image_path = os.path.join("static", old_image_filename)
                            new_image_path = os.path.join("static", new_image_filename)

                            # Handle barcode renaming if name changed
                            if old_name != new_name_cleaned:
                                old_barcode_path = f"barcodes/{clean_product_name_for_filename(old_name)}_barcode.png"
                                new_barcode_path = f"barcodes/{clean_product_name_for_filename(new_name_cleaned)}_barcode.png"
                                
                                if os.path.exists(old_barcode_path):
                                    try:
                                        os.rename(old_barcode_path, new_barcode_path)
                                        update_product_barcode(product_to_update["id"], new_barcode_path)
                                        print(f"Renamed barcode: {old_barcode_path} → {new_barcode_path}")
                                    except Exception as e:
                                        st.warning(f"⚠️ Error renaming barcode: {e}")

                            # Image handling (same logic as original)
                            if os.path.exists(old_image_path) and old_name != new_name_cleaned:
                                try:
                                    os.rename(old_image_path, new_image_path)
                                    update_image(product_to_update["id"], new_image_filename)
                                    print(f"Renamed image: {old_image_path} → {new_image_path}")
                                except Exception as e:
                                    st.error(f"Error renaming image: {e}")

                            # Save new image if uploaded
                            if uploaded_image:
                                with open(new_image_path, "wb") as f:
                                    shutil.copyfileobj(uploaded_image, f)
                                update_image(product_to_update["id"], new_image_filename)
                                st.success("✅ New image uploaded successfully.")

                                if old_image_path != new_image_path and os.path.exists(old_image_path):
                                    try:
                                        os.remove(old_image_path)
                                        print(f"🗑️ Deleted old image: {old_image_path}")
                                    except Exception as e:
                                        st.warning(f"⚠️ Failed to delete old image: {e}")

                            # Update Product Info
                            update_name(product_to_update["id"], new_name_cleaned)
                            update_price(product_to_update["id"], new_price)
                            update_cost_price(product_to_update["id"], new_cost_price)
                            update_stock(product_to_update["id"], new_stock)

                            selected_category = next((category for category in categories if category["name"] == selected_category_name), None)
                            if selected_category:
                                update_category(product_to_update["id"], selected_category["id"])

                            # Update session state immediately
                            for product in st.session_state.products:
                                if product["id"] == product_to_update["id"]:
                                    product["name"] = new_name_cleaned
                                    product["price"] = new_price
                                    product["cost_price"] = new_cost_price
                                    product["stock"] = new_stock
                                    product["category"] = selected_category_name

                            # Store success message in session state
                            st.session_state["success_message"] = f"""
                            ✅ **Product Updated Successfully!**  
                            - **Name:** {new_name_cleaned}  
                            - **Selling Price:** Rs. {new_price:.2f}  
                            - **Cost Price:** Rs. {new_cost_price:.2f}  
                            - **Stock:** {new_stock}  
                            - **Category:** {selected_category_name}
                            """

                            st.rerun()
                        else:
                            st.error("❌ Product name cannot be empty.")

     # All products page 
    elif sub_menu == "All Products":
        st.header(" All Available Products")

        # Fetch categories
        categories = fetch_categories_from_db()
        category_options = ["All"] + [cat["name"] for cat in categories]

        # Create a single row with 4 columns
        col1, col2, col3, col4 = st.columns([2, 3, 1, 1])  # Adjust width ratios as needed

        with col1:
            selected_category = st.selectbox("Category", category_options, key="category_select")

        with col2:
            search_query = st.text_input("Search", key="product_search")

        # Fetch and filter products
        _search_branch_id = st.session_state.user.get("branch_id") if st.session_state.get("logged_in") and "user" in st.session_state else None
        all_products = fetch_products(branch_id=_search_branch_id)

        if selected_category != "All":
            all_products = [p for p in all_products if p['category'] == selected_category]

        if search_query:
            all_products = [p for p in all_products if search_query.lower() in p['name'].lower()]

        # Fixed entries per page
        entries_per_page = 10
        total_pages = math.ceil(len(all_products) / entries_per_page)

        with col3:
            current_page = st.number_input("Page", min_value=1, max_value=total_pages if total_pages else 1, step=1, key="product_page")

        with col4:
            st.markdown(f"**Page {int(current_page)}/{total_pages}**")

        # Paginate products
        start_idx = (int(current_page) - 1) * entries_per_page
        end_idx = start_idx + entries_per_page
        paginated_products = all_products[start_idx:end_idx]

        # Display results
        if paginated_products:
            st.table(pd.DataFrame(paginated_products))
        else:
            st.warning("No products match your filters or search.")





    # Add a product 
    # Modify your 'Add a Product' function to integrate barcode generation
    # Modify your 'Add a Product' function to integrate barcode generation
    elif sub_menu == "Add a Product":
        st.header("➕ Add New Product")

        # Fetch categories from the database
        categories = fetch_categories_from_db()
        category_names = [category["name"] for category in categories] if categories else []

        # Create layout: 3 columns for input + 1 column for image
        col1, col2, col3, col4 = st.columns([2, 2, 2, 2])

        with col1:
            new_product_name = st.text_input("Product Name")

        with col2:
            new_product_price = st.number_input("Selling Price", min_value=0.01, step=0.01)

        with col3:
            new_product_cost_price = st.number_input("Cost Price", min_value=0.01, step=0.01)

        with col4:
            new_product_stock = st.number_input("Stock Quantity", min_value=0, step=1)

        col5, col6 = st.columns([3, 1])

        with col5:
            selected_category_name = st.selectbox("Category", category_names if category_names else ["General"])
        
        with col6:
            new_product_image = st.file_uploader("Image", type=["jpg", "jpeg", "png"])

        st.markdown("---")

        if st.button("✅ Add Product"):
            if new_product_name.strip():
                image_filename = None
                if new_product_image:
                    image_filename = save_product_image(new_product_image.getvalue(), new_product_name)

                _inv_branch_id = st.session_state.user.get("branch_id") if st.session_state.get("logged_in") and "user" in st.session_state else None
                product_id = add_product(
                    new_product_name.strip(),
                    new_product_price,
                    new_product_cost_price,
                    new_product_stock,
                    selected_category_name,
                    image_filename,
                    branch_id=_inv_branch_id
                )

                if product_id:
                    barcode_path = generate_barcode(product_id, new_product_name.strip())
                    log_activity(f"Added new product: {new_product_name.strip()} in category '{selected_category_name}'")
                    update_product_barcode(product_id, barcode_path, branch_id=_inv_branch_id)

                    st.session_state["success_message"] = f"✅ Product '{new_product_name.strip()}' added successfully!"
                    st.session_state.products = fetch_products(branch_id=_inv_branch_id)
                    st.rerun()
                else:
                    st.error("❌ Error adding product.")
            else:
                st.error("⚠️ Product name is required.")

        # Show success message
        if "success_message" in st.session_state:
            st.success(st.session_state["success_message"])
            del st.session_state["success_message"]

        st.header(" All Available Products")

        _list_branch_id = st.session_state.user.get("branch_id") if st.session_state.get("logged_in") and "user" in st.session_state else None
        st.session_state.products = fetch_products(branch_id=_list_branch_id)
        if st.session_state.products:
            products_df = pd.DataFrame(st.session_state.products)
            st.table(products_df)
        else:
            st.warning("No products available.")

        # Download barcode
        if 'barcode_path' in locals() and barcode_path:
            with open(barcode_path, "rb") as barcode_file:
                st.download_button(
                    label="⬇️ Download Barcode",
                    data=barcode_file,
                    file_name=f"{new_product_name.strip()}_barcode.png",
                    mime="image/png"
                )

# DELETE A PRODUCT
    elif sub_menu == "Delete a Product":
        st.header("Delete Product ❌")
        if st.session_state.user['role'] != 'admin':
            st.warning("❌ You do not have permission to delete this products.")
            st.stop()

        # Ensure products are loaded into session state
        if "products" not in st.session_state:
            _del_branch_id = st.session_state.user.get("branch_id") if st.session_state.get("logged_in") and "user" in st.session_state else None
            st.session_state.products = fetch_products(branch_id=_del_branch_id)

        if st.session_state.products:
            product_names = [product["name"] for product in st.session_state.products]
            selected_product_name = st.selectbox("Select Product to Delete", product_names)

            # Find selected product
            selected_product = next((product for product in st.session_state.products if product["name"] == selected_product_name), None)

            # **Delete Button**
            if st.button("Delete Product ❌"):

                if selected_product:
                    delete_product_from_db(selected_product["id"])
                    log_activity(f"Deleted product: {selected_product_name}")

                    # **Delete the product image**
                    if delete_product_image(selected_product_name):
                        st.success(f"Product '{selected_product_name}' and its image deleted successfully!")
                    else:
                        st.warning(f"Product '{selected_product_name}' deleted, but no image found.")

                    # **Update session state immediately after deletion**
                    st.session_state.products = [p for p in st.session_state.products if p["id"] != selected_product["id"]]

                    st.rerun()  # Refresh UI
                else:
                    st.error("Product not found!")

        # **Show Updated Product List**
        if st.session_state.products:
            st.subheader("All Available Products")
            products_df = pd.DataFrame(st.session_state.products)
            st.table(products_df)
        else:
            st.warning("No products available to delete.")

#  Manage categories like add delete and view categories.
    elif sub_menu == "Add a Category":
        st.header("Manage Categories")

        # Step 1: Add a New Category
        st.subheader("Add New Category ✅ ")
        new_category_name = st.text_input("Category Name")

        if st.button("Add Category"):
            if new_category_name.strip():
                add_category(new_category_name.strip())

                # Log the category addition
                log_activity(f"Added new category: {new_category_name.strip()}")

                # Store success message in session state
                st.session_state["success_message"] = f"Category '{new_category_name.strip()}' added successfully!"
                st.rerun()  # Refresh the page
            else:
                st.error("Category name cannot be empty.")

        # Display success message after refresh
        if "success_message" in st.session_state:
            st.success(st.session_state["success_message"])
            del st.session_state["success_message"]  # Clear after displaying

        # Step 2: Delete a Category
        st.subheader("Delete a Category ❌")

        # Fetch all categories
        categories = fetch_categories_from_db()

        if categories:
            category_names = [category["name"] for category in categories]
            selected_category_name = st.selectbox("Select Category to Delete", category_names)

            # Find the selected category ID
            selected_category = next((category for category in categories if category["name"] == selected_category_name), None)

            # Delete button
            if st.button("Delete Category"):
                if selected_category:
                    delete_category(selected_category["id"])
                    log_activity(f"Deleted category: {selected_category_name}")

                    # Store success message in session state
                    st.session_state["success_message"] = f"Category '{selected_category_name}' deleted successfully!"
                    st.rerun()  # Refresh the page
                else:
                    st.error("Category not found!")

        # Step 3: View All Categories
        st.subheader("Existing Categories")

        if categories:
            # Convert categories into a structured format for the table
            category_data = {"ID": [], "Category Name": []}
            for category in categories:
                category_data["ID"].append(category["id"])
                category_data["Category Name"].append(category["name"])
            
            # Display categories in a table
            st.table(category_data)