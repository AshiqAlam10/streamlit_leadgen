import streamlit as st
import pandas as pd
from database import *
from decimal import Decimal
from datetime import timedelta
from user_auth import has_module_access  # Add this import

#  for getting the current user
def get_current_user():
    """
    Get the current logged-in user's information
    Returns a dictionary with user info including role
    """
    # Implementation depends on how you store current user session
    # This might be in st.session_state['user'] or similar
    if 'user' in st.session_state:
        return st.session_state['user']
    return None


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
def record_customer_payment(customer_id, payment_amount):
    """
    Record payment for a customer across multiple sales using FIFO (First In, First Out) approach
    """
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Start transaction
        conn.autocommit = False
        
        # Get all pending sales for this customer ordered by date (FIFO)
        cursor.execute("""
            SELECT id, due_amount
            FROM sales
            WHERE customer_id = %s AND credit_sale = TRUE AND due_amount > 0
            ORDER BY sale_date ASC
        """, (customer_id,))
        pending_sales = cursor.fetchall()
        
        remaining_payment = payment_amount
        
        for sale_id, due_amount in pending_sales:
            if remaining_payment <= 0:
                break
                
            # Calculate payment for this sale
            payment_for_this_sale = min(remaining_payment, due_amount)
            
            # Update the sale record
            cursor.execute("""
                UPDATE sales 
                SET paid_amount = paid_amount + %s, 
                    due_amount = due_amount - %s
                WHERE id = %s
            """, (payment_for_this_sale, payment_for_this_sale, sale_id))
            
            # Record the payment in payments table
            cursor.execute("""
                INSERT INTO payments (sale_id, amount, payment_date)
                VALUES (%s, %s, NOW())
            """, (sale_id, payment_for_this_sale))
            
            remaining_payment -= payment_for_this_sale
        
        # Commit transaction
        conn.commit()
        conn.close()
        return True
        
    except Exception as e:
        # Rollback transaction on error
        conn.rollback()
        conn.close()
        st.error(f"Error recording payment: {str(e)}")
        return False


# At the time of invoice generation, save the PDF file permanently:
def generate_and_save_credit_invoice(sale_data):
    pdf = CreditSalePDF(customer_name=sale_data['customer'], sale_id=sale_data['sale_id'])
    pdf.add_page()
    pdf.add_sale_details(sale_data)

    # Create the directory if it doesn't exist
    invoice_dir = "invoices/credit_sales"
    os.makedirs(invoice_dir, exist_ok=True)

    # Filename with timestamp
    date_str = datetime.strptime(sale_data['date'], "%Y-%m-%d %H:%M:%S").strftime("%Y%m%d_%H%M%S")
    filename = f"credit_invoice_{sale_data['sale_id']}_{date_str}.pdf"
    filepath = os.path.join(invoice_dir, filename)

    # Save the PDF
    pdf.output(filepath)
    return filepath, filename



def fetch_credit_sales_history():
    """Fetch credit sales history with customer and product details."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT s.id AS sale_id, p.name AS product_name, si.quantity, si.sale_price, c.customer_name, s.sale_date, s.source, s.paid_amount, s.due_amount
        FROM sales s
        JOIN sale_items si ON s.id = si.sale_id
        JOIN products p ON si.product_id = p.id
        JOIN customers c ON s.customer_id = c.id
        WHERE s.credit_sale = TRUE
        ORDER BY s.sale_date DESC
    """)
    history = cursor.fetchall()
    conn.close()
    return history

def get_or_create_customer(customer_name):
    """Fetch or create a customer and return their ID."""
    conn = get_db_connection()
    cursor = conn.cursor()

    # Check if the customer already exists
    cursor.execute("SELECT id FROM customers WHERE customer_name = %s", (customer_name,))
    result = cursor.fetchone()

    if result:
        customer_id = result[0]
    else:
        # If customer doesn't exist, create a new customer
        cursor.execute("INSERT INTO customers (customer_name) VALUES (%s)", (customer_name,))
        conn.commit()
        customer_id = cursor.lastrowid

    conn.close()
    return customer_id


def add_credit_sale(cart, customer_id, paid_amount):
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        # Calculate total price and due amount for the entire cart
        total_price = Decimal(str(sum(item["quantity"] * item["sale_price"] for item in cart)))
        due_amount = total_price - paid_amount

        # Get the current date and calculate payment due date
        current_date = datetime.now()
        payment_due_date = current_date + timedelta(weeks=1)

        # Insert a single record for the entire credit sale (sale record)
        cursor.execute("""
            INSERT INTO sales (customer_id, total_price, paid_amount, due_amount, credit_sale, payment_due_date, sale_date, source)
            VALUES (%s, %s, %s, %s, TRUE, %s, %s, 'Credit Sales')
        """, (customer_id, total_price, paid_amount, due_amount, payment_due_date, current_date))
        
        # Get the sale_id from the inserted sale record
        sale_id = cursor.lastrowid

        # Insert each item from the cart into the sale_items table under the same sale_id
        for item in cart:
            # Ensure that sale_price exists; if not, set it to 0.00
            sale_price = item.get("sale_price")
            if sale_price is None:
                sale_price = Decimal("0.00")  # or you might use the product's price as a fallback

            cursor.execute("""
                INSERT INTO sale_items (sale_id, product_id, quantity, sale_price)
                VALUES (%s, %s, %s, %s)
            """, (sale_id, item["product_id"], item["quantity"], sale_price))

            # Deduct stock from the product
            cursor.execute("UPDATE products SET stock = stock - %s WHERE id = %s", (item["quantity"], item["product_id"]))

        conn.commit()
        return sale_id  # Return the sale_id instead of True

    except Exception as e:
        st.error(f"Error: {e}")
        conn.rollback()
        return False
    finally:
        conn.close()


def record_payment(sale_id, amount):
    """Record a payment towards a credit sale."""
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        # Insert the payment into the 'payments' table
        cursor.execute("""
            INSERT INTO payments (sale_id, amount, payment_date)
            VALUES (%s, %s, NOW())
        """, (sale_id, amount))
        conn.commit()

        # Now update the paid_amount and due_amount in the 'sales' table
        cursor.execute("""
            UPDATE sales
            SET paid_amount = paid_amount + %s,
                due_amount = due_amount - %s
            WHERE id = %s
        """, (amount, amount, sale_id))
        conn.commit()

        return True
    except Exception as e:
        st.error(f"Error: {e}")
        conn.rollback()
        return False
    finally:
        conn.close()

def fetch_products():
    """Fetch the list of products."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, name, stock, price FROM products")
    products = cursor.fetchall()
    conn.close()
    return products

def fetch_customers():
    """Fetch the list of customers."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, customer_name FROM customers")
    customers = cursor.fetchall()
    conn.close()
    return customers

def get_customer_balance(customer_id):
    """Get the outstanding balance for a customer."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT SUM(cs.total_price) - IFNULL(SUM(p.amount), 0) AS balance
        FROM sales cs
        LEFT JOIN payments p ON cs.id = p.sale_id
        WHERE cs.customer_id = %s AND cs.credit_sale = TRUE
    """, (customer_id,))
    result = cursor.fetchone()
    conn.close()
    return result[0] if result[0] is not None else 0

def fetch_payments_for_sale(sale_id):
    """Fetch payment history for a specific sale ID."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT amount, payment_date FROM payments WHERE sale_id = %s ORDER BY payment_date", (sale_id,))
    payments = cursor.fetchall()
    conn.close()
    return payments


# this is the new function to edit the invoice
# Database function to update credit sale
# Database function to update credit sale (MySQL version)
def update_credit_sale(sale_id, customer_name, items, paid_amount):
    """
    Update an existing credit sale with new data
    This function should handle:
    1. Update customer information
    2. Delete existing sale items
    3. Insert new sale items
    4. Update stock levels
    5. Update payment records
    """
    conn = get_db_connection()
    if not conn:
        return False
    
    cursor = conn.cursor()
    
    try:
        # Start transaction
        cursor.execute("START TRANSACTION")
        
        # 1. Get original sale data for stock reversal
        cursor.execute("""
            SELECT product_id, quantity FROM sale_items 
            WHERE sale_id = %s
        """, (sale_id,))
        original_items = cursor.fetchall()
        
        # 2. Reverse stock changes from original sale
        for product_id, quantity in original_items:
            cursor.execute("""
                UPDATE products 
                SET stock = stock + %s 
                WHERE id = %s
            """, (quantity, product_id))
        
        # 3. Get or create customer (FIXED: using customer_name instead of name)
        cursor.execute("SELECT id FROM customers WHERE customer_name = %s", (customer_name,))
        customer_result = cursor.fetchone()
        
        if customer_result:
            customer_id = customer_result[0]
        else:
            # Create new customer (FIXED: using customer_name instead of name)
            cursor.execute("INSERT INTO customers (customer_name) VALUES (%s)", (customer_name,))
            customer_id = cursor.lastrowid
        
        # 4. Delete existing sale items
        cursor.execute("DELETE FROM sale_items WHERE sale_id = %s", (sale_id,))
        
        # 5. Calculate new totals
        total_amount = Decimal(str(sum(item['total'] for item in items)))
        due_amount = total_amount - Decimal(str(paid_amount))
        
        # 6. Update main sales record
        cursor.execute("""
            UPDATE sales 
            SET customer_id = %s, total_price = %s, paid_amount = %s, due_amount = %s
            WHERE id = %s
        """, (customer_id, total_amount, paid_amount, due_amount, sale_id))
        
        # 7. Insert new sale items
        for item in items:
            # Get or create product (FIXED: using name instead of assuming wrong column)
            cursor.execute("SELECT id FROM products WHERE name = %s", (item['product'],))
            product_result = cursor.fetchone()
            
            if product_result:
                product_id = product_result[0]
            else:
                # Create new product with default category
                cursor.execute("""
                    INSERT INTO products (name, price, cost_price, stock, category_id) 
                    VALUES (%s, %s, 0, 0, 1)
                """, (item['product'], item['sale_price']))
                product_id = cursor.lastrowid
            
            # Insert sale item
            cursor.execute("""
                INSERT INTO sale_items 
                (sale_id, product_id, quantity, sale_price) 
                VALUES (%s, %s, %s, %s)
            """, (sale_id, product_id, item['quantity'], item['sale_price']))
            
            # Update stock (deduct new quantity)
            cursor.execute("""
                UPDATE products 
                SET stock = stock - %s 
                WHERE id = %s
            """, (item['quantity'], product_id))
        
        # Commit transaction
        cursor.execute("COMMIT")
        conn.close()
        
        return True
        
    except Exception as e:
        # Rollback on error
        cursor.execute("ROLLBACK")
        conn.close()
        print(f"Error updating credit sale: {e}")
        return False

from fpdf import FPDF

class CreditSalePDF(FPDF):
    def __init__(self, customer_name, sale_id):
        super().__init__()
        self.page_width = 210
        self.left_margin = 10
        self.right_margin = 10
        self.customer_name = customer_name
        self.sale_id = sale_id
        self.set_auto_page_break(auto=True, margin=15)

    def header(self):
        self.set_fill_color(54, 95, 145)
        self.rect(0, 0, self.page_width, 25, style='F')
        self.set_text_color(255, 255, 255)
        self.set_font('Arial', 'B', 16)
        self.set_xy(self.left_margin + 35, 8)
        self.cell(0, 8, "WALL MASTER", ln=True)
        self.set_font('Arial', '', 11)
        self.set_x(self.left_margin + 35)
        self.cell(0, 8, f"Credit Sale Invoice - {self.customer_name}", ln=True)
        self.set_text_color(0, 0, 0)
        self.ln(5)

    def footer(self):
        self.set_y(-15)
        self.set_font('Arial', 'I', 8)
        self.set_text_color(100, 100, 100)
        self.cell(0, 10, f'Page {self.page_no()} - Generated on {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}', 0, 0, 'C')

    def add_sale_details(self, sale_data):
        self.set_font('Arial', '', 11)
        self.cell(0, 8, f"Sale ID: {sale_data['sale_id']}", ln=True)
        self.cell(0, 8, f"Customer: {sale_data['customer']}", ln=True)
        self.cell(0, 8, f"Date: {sale_data['date']}", ln=True)
        self.cell(0, 8, f"Source: {sale_data['source']}", ln=True)
        self.ln(5)

        # Table Headers
        self.set_fill_color(54, 95, 145)  # Blue fill
        self.set_text_color(255, 255, 255)  # White text
        self.set_font('Arial', 'B', 11)

        self.cell(70, 8, "Product", 1, 0, 'C', fill=True)
        self.cell(30, 8, "Quantity", 1, 0, 'C', fill=True)
        self.cell(40, 8, "Unit Price", 1, 0, 'C', fill=True)
        self.cell(40, 8, "Total", 1, 1, 'C', fill=True)

        # Reset text color to black for the table rows
        self.set_text_color(0, 0, 0)

        # Table Rows
        self.set_font('Arial', '', 11)
        for item in sale_data['products']:
            # Calculate height required for product name
            product_name = item['product'].split(' (Stock')[0] if ' (Stock' in item['product'] else item['product']
            line_height = 8
            text_width = 70
            num_lines = len(self.multi_cell(text_width, line_height, product_name, border=0, align='L', split_only=True))
            cell_height = line_height * num_lines

            x = self.get_x()
            y = self.get_y()

            # Product (wrapped)
            self.multi_cell(70, line_height, product_name, border=1)
            self.set_xy(x + 70, y)

            # Quantity
            self.cell(30, cell_height, str(item['quantity']), 1, 0)

            # Unit Price - handle both sale_price and unit_price cases
            unit_price = item.get('sale_price', item.get('unit_price', 0.00))
            self.cell(40, cell_height, f"Rs. {float(unit_price):.2f}", 1, 0)

            # Total
            self.cell(40, cell_height, f"Rs. {item['total']:.2f}", 1, 1)

        self.ln(5)
        self.cell(0, 8, f"Total Price: Rs. {sale_data['total_price']:.2f}", ln=True)
        self.cell(0, 8, f"Paid Amount: Rs. {sale_data['paid_amount']:.2f}", ln=True)
        self.cell(0, 8, f"Due Amount: Rs. {sale_data['due_amount']:.2f}", ln=True)




def credit_sales_page():
    st.sidebar.title("ALIF ERP")
    if st.button("Back to Home"):
        go_to_page("Home")
    
    sub_menu = st.sidebar.selectbox("Select Option", ["Record Credit Sale", "Credit Sales History", "Update Payment","All Invoices"])

    if sub_menu == "Record Credit Sale":
        st.header("📝 Record Credit Sale")

        # Session state for cart
        if "credit_sales_cart" not in st.session_state:
            st.session_state.credit_sales_cart = []

        # Fetch products from the database
        products = fetch_products()

        # Create a list of product names for the selectbox (with option to type new ones)
        product_names = []
        product_data = {}
        
        if products:
            for p in products:
                product_names.append(p[1])  # product name
                product_data[p[1]] = {
                    "id": p[0],
                    "stock": p[2],
                    "price": p[3]
                }
        
        # Product name input with selectbox that allows typing new names
        product_name = st.selectbox(
            "Product Name (Select existing or type new)", 
            options=[""] + product_names,
            index=0,
            format_func=lambda x: x if x else "Type new product name..."
        )
        
        # If empty option is selected, show text input for new product
        if not product_name:
            product_name = st.text_input("Enter new product name")
        
        # Check if product exists
        is_existing_product = product_name in product_data
        
        if product_name:
            # Show product info if it exists
            if is_existing_product:
                st.info(f"📦 Existing Product - Stock: {product_data[product_name]['stock']}, Price: Rs.{product_data[product_name]['price']:,.2f}")
                default_price = product_data[product_name]['price']
                if product_data[product_name]['stock'] <= 0:
                    st.warning(f"Current stock: {product_data[product_name]['stock']}. This will create negative stock.")
            else:
                st.success(f"🆕 New Product - Will be created automatically")
                default_price = 0.01
            
            # Quantity and price input
            col1, col2 = st.columns(2)
            with col1:
                quantity = st.number_input("Enter Quantity to Sell", min_value=1, step=1)
            with col2:
                custom_price = st.number_input("Sale Price", min_value=0.01, step=0.01, value=float(default_price))
            
            # Customer name input
            customer_name = st.text_input("Customer Name", max_chars=255)
            
            # Add to cart
            if st.button("Add to Cart"):
                if not customer_name.strip():
                    st.error("Customer Name is required!")
                    return
                if not product_name.strip():
                    st.error("Product name is required!")
                    return
                
                # Check if product already exists in cart
                existing_item_index = None
                for i, item in enumerate(st.session_state.credit_sales_cart):
                    if item["product_name"] == product_name.strip() and item["customer_name"] == customer_name:
                        existing_item_index = i
                        break
                
                if existing_item_index is not None:
                    # Update existing item quantity
                    st.session_state.credit_sales_cart[existing_item_index]["quantity"] += quantity
                    st.success(f"Updated quantity for '{product_name}' in cart.")
                else:
                    # Add new item to cart
                    st.session_state.credit_sales_cart.append({
                        "product_id": product_data[product_name]["id"] if is_existing_product else None,
                        "product_name": product_name.strip(),
                        "quantity": quantity,
                        "sale_price": custom_price,
                        "customer_name": customer_name,
                        "is_new_product": not is_existing_product
                    })
                    
                    status = "existing" if is_existing_product else "new"
                    st.success(f"Added {quantity} units of {status} product '{product_name}' to the cart.")

        # Display cart and editing functionality
        if st.session_state.credit_sales_cart:
            st.subheader("🛒 Credit Sales Cart")
            
            # Display cart items
            cart_display = []
            for i, item in enumerate(st.session_state.credit_sales_cart):
                cart_display.append({
                    "Index": i,
                    "Product": item["product_name"],
                    "Customer": item["customer_name"],
                    "Quantity": item["quantity"],
                    "Sale Price": f"Rs.{item['sale_price']:,.2f}",
                    "Total": f"Rs.{item['quantity'] * item['sale_price']:,.2f}",
                    "Status": "New Product" if item["is_new_product"] else "Existing"
                })
            
            cart_df = pd.DataFrame(cart_display)
            # Don't show the Index column to users
            display_df = cart_df.drop('Index', axis=1)
            st.table(display_df)

            # Cart item management section
            st.subheader("🛠️ Manage Cart Items")
            
            if st.session_state.credit_sales_cart:
                # Create options for selectbox
                cart_options = []
                for i, item in enumerate(st.session_state.credit_sales_cart):
                    cart_options.append(f"{i}: {item['product_name']} - {item['customer_name']}")
                
                col1_edit, col2_edit = st.columns([2, 1])
                
                with col1_edit:
                    selected_option = st.selectbox(
                        "Select Item to Edit:", 
                        options=cart_options,
                        key="cart_item_selector"
                    )
                
                if selected_option:
                    # Extract the index from the selected option
                    selected_index = int(selected_option.split(':')[0])
                    selected_item = st.session_state.credit_sales_cart[selected_index]
                    
                    with col2_edit:
                        new_quantity = st.number_input(
                            "New Quantity:",
                            min_value=1,
                            value=selected_item["quantity"],
                            step=1,
                            key="edit_quantity_input"
                        )
                    
                    # Edit controls in columns
                    col1_controls, col2_controls, col3_controls = st.columns([1, 1, 1])
                    
                    with col1_controls:
                        if st.button("✏️ Update Quantity"):
                            st.session_state.credit_sales_cart[selected_index]["quantity"] = new_quantity
                            st.success(f"Updated quantity for {selected_item['product_name']}")
                            st.rerun()
                    
                    with col2_controls:
                        # Price editing
                        new_price = st.number_input(
                            "New Price:",
                            min_value=0.01,
                            value=selected_item["sale_price"],
                            step=0.01,
                            key="edit_price_input"
                        )
                        
                        if st.button("💰 Update Price"):
                            st.session_state.credit_sales_cart[selected_index]["sale_price"] = new_price
                            st.success(f"Updated price for {selected_item['product_name']}")
                            st.rerun()
                    
                    with col3_controls:
                        if st.button("🗑️ Remove Item"):
                            removed_item = st.session_state.credit_sales_cart.pop(selected_index)
                            st.success(f"Removed {removed_item['product_name']} from cart")
                            st.rerun()
                
                # Clear all cart button
                if st.button("🗑️ Clear Entire Cart", type="secondary"):
                    st.session_state.credit_sales_cart = []
                    st.success("Cart cleared!")
                    st.rerun()

            # Grand total
            grand_total = sum(item["quantity"] * item["sale_price"] for item in st.session_state.credit_sales_cart)
            st.markdown(f"### 🧾 Total Price: Rs. {grand_total:,.2f}")

            # Paid and due amount
            paid_amount = Decimal(st.number_input("Enter Paid Amount", min_value=0.00, step=10.00, format="%.2f"))
            due_amount = Decimal(grand_total) - paid_amount
            st.markdown(f"### 🔻 Due Amount: Rs. {due_amount:,.2f}")

            if st.button("Finalize Credit Sale"):
                # Validate that all items have the same customer
                customer_names = set(item["customer_name"] for item in st.session_state.credit_sales_cart)
                if len(customer_names) > 1:
                    st.error("All items in the cart must belong to the same customer. Please remove items or create separate sales.")
                    return
                
                # Get customer name from the first item in cart
                customer_name = st.session_state.credit_sales_cart[0]["customer_name"]
                
                # Create or get customer automatically
                customer_id = get_or_create_customer(customer_name)
                
                # Process cart items and create new products if needed
                processed_cart = []
                for item in st.session_state.credit_sales_cart:
                    if item["is_new_product"]:
                        # Create new product with default values
                        product_id = add_product(
                            name=item["product_name"],
                            price=item["sale_price"],  # Use the sale price as product price
                            cost_price=0.0,  # Default cost price
                            stock=0,  # Default stock (will go negative)
                            category_name="General",  # Default category
                            image_path=None  # No image
                        )
                        
                        if product_id:
                            st.success(f"✅ New product '{item['product_name']}' created successfully!")
                            # Update the item with the new product_id
                            item["product_id"] = product_id
                        else:
                            st.error(f"Failed to create product '{item['product_name']}'")
                            return
                    
                    processed_cart.append(item)
                
                # Get the current date and time
                now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

                # Call add_credit_sale with processed cart
                sale_id = add_credit_sale(cart=processed_cart, customer_id=customer_id, paid_amount=paid_amount)

                if sale_id:
                    # Create PDF
                    pdf = CreditSalePDF(customer_name, sale_id)
                    pdf.add_page()
                    pdf.add_sale_details({
                        "sale_id": sale_id,
                        "customer": customer_name,
                        "date": now,
                        "source": "Credit Sales",
                        "products": [
                            {
                                "product": item["product_name"],
                                "quantity": item["quantity"],
                                "unit_price": item["sale_price"],
                                "total": item["quantity"] * item["sale_price"]
                            } for item in processed_cart
                        ],
                        "total_price": grand_total,
                        "paid_amount": float(paid_amount),
                        "due_amount": float(due_amount)
                    })

                    pdf_path = f"/tmp/credit_invoice_{sale_id}.pdf"
                    pdf.output(pdf_path)

                    with open(pdf_path, "rb") as f:
                        st.download_button(
                            label="📄 Download Invoice PDF",
                            data=f,
                            file_name=f"Credit_Invoice_{sale_id}.pdf",
                            mime="application/pdf"
                        )

                    st.success(f"Credit sale recorded successfully for {len(processed_cart)} products.")
                    
                    # Show sale summary
                    st.subheader("🧾 Sale Summary")
                    st.write(f"**Sale ID:** {sale_id}")
                    st.write(f"**Customer:** {customer_name}")
                    st.write(f"**Total Amount:** Rs.{grand_total:,.2f}")
                    st.write(f"**Paid:** Rs.{paid_amount:,.2f} | **Due:** Rs.{due_amount:,.2f}")
                    st.write("**Products Sold:**")
                    
                    # Show which products were newly created
                    summary_data = []
                    for item in processed_cart:
                        summary_data.append({
                            "Product": item["product_name"],
                            "Quantity": item["quantity"],
                            "Price": f"Rs.{item['sale_price']:,.2f}",
                            "Status": "🆕 New" if item["is_new_product"] else "📦 Existing"
                        })
                    
                    st.table(pd.DataFrame(summary_data))
                    
                    # Clear cart
                    st.session_state.credit_sales_cart = []
                    st.rerun()
                else:
                    st.error("Failed to finalize the credit sale.")
          


 
    elif sub_menu == "Customer Ledger":
        from main_ledger import customer_ledger
        customer_ledger()


    elif sub_menu == "Credit Sales History":
        st.header("📜 Credit Sales History")

        history = fetch_credit_sales_history()
        if not history:
            st.info("No credit sales found.")
        else:
            df = pd.DataFrame(history, columns=[
                "Sale ID", "Product", "Quantity", "Sale Price", "Customer", "Sale Date", "Source", "Paid Amount", "Due Amount"
            ])

            # Group by Sale ID to show all products under a single sale
            grouped = df.groupby("Sale ID")

            for sale_id, group in grouped:
                customer = group["Customer"].iloc[0]
                date = group["Sale Date"].iloc[0]
                source = group["Source"].iloc[0]
                total_price = (group["Quantity"] * group["Sale Price"]).sum()
                paid_amount = group["Paid Amount"].iloc[0]
                due_amount = group["Due Amount"].iloc[0]

                with st.expander(f"🧾 Sale ID: {sale_id} | Customer: {customer} | Date: {date} | Source: {source}"):
                    st.markdown(f"""
                    **Total Price:** Rs. {total_price:,.2f}
                    **Paid Amount:** Rs. {paid_amount:,.2f}
                    **Due Amount:** Rs. {due_amount:,.2f}
                    """)

                    # Display product-wise details for the sale
                    # Display product-wise details for the sale
                    st.subheader("Products")

                    # ✅ Fix: Make a copy of the group slice to avoid SettingWithCopyWarning
                    details_df = group[["Product", "Quantity", "Sale Price"]].copy()

                    # Now safe to modify
                    details_df["Total Price"] = details_df["Quantity"] * details_df["Sale Price"]
                    details_df["Total Price"] = details_df["Total Price"].apply(lambda x: f"Rs.{x:,.2f}")

                    # Display the table
                    st.table(details_df.reset_index(drop=True))


                    # Fetch and display payment history for this sale
                    # payments = fetch_payments_for_sale(sale_id)
                    # if payments:
                    #     st.subheader("Payment History")
                    #     payments_df = pd.DataFrame(payments, columns=["Amount Paid", "Payment Date"])
                    #     payments_df["Payment Date"] = pd.to_datetime(payments_df["Payment Date"]).dt.strftime("%Y-%m-%d %I:%M %p")
                    #     st.table(payments_df)
                    #     total_paid_in_history = sum(payment[0] for payment in payments)
                    #     st.markdown(f"**Total Payments Recorded:** Rs. {total_paid_in_history:,.2f}")
                    # else:
                    #     st.info("No payments recorded for this sale yet.")

                    # 📜 Payment History with running due
                    payments = fetch_payments_for_sale(sale_id)
                    if payments:
                        st.subheader("💰 Payment History with Due Update")
                        payment_records = []
                        running_due = total_price
                        for amount, p_date in payments:
                            running_due -= amount
                            payment_records.append({
                                "Date": pd.to_datetime(p_date).strftime("%Y-%m-%d %I:%M %p"),
                                "Amount Paid (Rs.)": f"Rs. {amount:,.2f}",
                                "Remaining Due (Rs.)": f"Rs. {running_due:,.2f}"
                            })
                        payment_df = pd.DataFrame(payment_records)
                        st.table(payment_df)
                    else:
                        st.info("No payments recorded for this sale yet.")

    elif sub_menu == "Update Payment":
        st.header("💰 Update Payment Installment")
        
        # Fetch credit sales with pending dues
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Show total outstanding due across all credit sales
        cursor.execute("""
            SELECT SUM(due_amount)
            FROM sales
            WHERE credit_sale = TRUE AND due_amount > 0
        """)
        total_due_all = cursor.fetchone()[0] or 0
        st.info(f"🧮 **Total Due Across All Customers:** Rs.{Decimal(total_due_all):,.2f}")
        
        # Payment mode selection
        st.markdown("### 🔄 Choose Payment Mode")
        payment_mode = st.radio(
            "Select how you want to record payment:",
            options=["👥 Customer-Based Payment", "🧾 Individual Sale Payment"],
            index=0,
            horizontal=True
        )
        
        st.markdown("---")
        
        if payment_mode == "👥 Customer-Based Payment":
            # ====================
            # CUSTOMER-BASED PAYMENT MODE
            # ====================
            
            # Fetch customers with pending dues
            cursor.execute("""
                SELECT c.id, c.customer_name, SUM(s.due_amount) as total_due, COUNT(s.id) as pending_sales
                FROM sales s
                JOIN customers c ON s.customer_id = c.id
                WHERE s.credit_sale = TRUE AND s.due_amount > 0
                GROUP BY c.id, c.customer_name
                ORDER BY total_due DESC
            """)
            customers_with_dues = cursor.fetchall()
            
            if not customers_with_dues:
                st.info("✅ All credit sales are fully paid!")
            else:
                # Customer selection
                st.markdown("### 👥 Select Customer")
                customer_options = {
                    f"👤 {customer[1]} | 💰 Total Due: Rs.{customer[2]:,.2f} | 📊 {customer[3]} Pending Sales": 
                    customer[0] for customer in customers_with_dues
                }
                
                selected_customer_display = st.selectbox("Select a Customer to Record Payment", list(customer_options.keys()))
                selected_customer_id = customer_options[selected_customer_display]
                
                # Get selected customer details
                selected_customer = next(c for c in customers_with_dues if c[0] == selected_customer_id)
                customer_name = selected_customer[1]
                total_customer_due = selected_customer[2]
                
                # Show customer's pending sales breakdown
                st.markdown(f"### 📋 Pending Sales for {customer_name}")
                cursor.execute("""
                    SELECT id, sale_date, total_price, paid_amount, due_amount
                    FROM sales
                    WHERE customer_id = %s AND credit_sale = TRUE AND due_amount > 0
                    ORDER BY sale_date ASC
                """, (selected_customer_id,))
                pending_sales = cursor.fetchall()
                
                # Display pending sales in a nice format
                st.markdown("**📊 Sales Breakdown:**")
                for sale in pending_sales:
                    sale_id, sale_date, total_price, paid_amount, due_amount = sale
                    st.markdown(f"🧾 **Sale ID {sale_id}** | 📅 {sale_date} | 💰 Total: Rs.{total_price:,.2f} | ✅ Paid: Rs.{paid_amount:,.2f} | ❌ Due: Rs.{due_amount:,.2f}")
                
                st.success(f"💵 **Total Outstanding for {customer_name}:** Rs.{total_customer_due:,.2f}")
                
                # Payment input
                st.markdown("### 💳 Enter Payment Details")
                payment_amount = Decimal(st.number_input(
                    f"Payment Amount (Rs.) - Max: Rs.{total_customer_due:,.2f}", 
                    min_value=0.00, 
                    max_value=float(total_customer_due),
                    step=10.00, 
                    format="%.2f"
                ))
                
                # Show payment allocation preview
                if payment_amount > 0:
                    st.markdown("### 🔍 Payment Allocation Preview")
                    remaining_payment = payment_amount
                    allocation_preview = []
                    
                    for sale in pending_sales:
                        sale_id, sale_date, total_price, paid_amount, due_amount = sale
                        if remaining_payment <= 0:
                            allocation_preview.append((sale_id, 0, due_amount, "No Payment"))
                        elif remaining_payment >= due_amount:
                            allocation_preview.append((sale_id, due_amount, 0, "✅ Fully Paid"))
                            remaining_payment -= due_amount
                        else:
                            allocation_preview.append((sale_id, remaining_payment, due_amount - remaining_payment, "⚠️ Partial Payment"))
                            remaining_payment = 0
                    
                    # Display allocation table
                    for preview in allocation_preview:
                        sale_id, payment_for_sale, remaining_due, status = preview
                        if payment_for_sale > 0:
                            st.success(f"🧾 Sale ID {sale_id}: Pay Rs.{payment_for_sale:,.2f} | Remaining Due: Rs.{remaining_due:,.2f} | {status}")
                        else:
                            st.info(f"🧾 Sale ID {sale_id}: Pay Rs.{payment_for_sale:,.2f} | Remaining Due: Rs.{remaining_due:,.2f} | {status}")
                
                # Submit Payment button
                if st.button("✅ Submit Customer Payment", key="customer_payment"):
                    if payment_amount <= 0:
                        st.warning("⚠️ Please enter a valid payment amount.")
                    elif payment_amount > total_customer_due:
                        st.warning("⚠️ Payment exceeds the total due amount.")
                    else:
                        success = record_customer_payment(customer_id=selected_customer_id, payment_amount=payment_amount)
                        if success:
                            st.success("✅ Payment recorded successfully!")
                            st.balloons()
                            # Refresh the page data
                            st.rerun()
                        else:
                            st.error("❌ Failed to record payment.")
                
                # Show recent payment history for this customer
                st.markdown(f"### 📜 Recent Payment History for {customer_name}")
                cursor.execute("""
                    SELECT p.amount, p.payment_date, s.id as sale_id
                    FROM payments p
                    JOIN sales s ON p.sale_id = s.id
                    WHERE s.customer_id = %s
                    ORDER BY p.payment_date DESC
                    LIMIT 10
                """, (selected_customer_id,))
                recent_payments = cursor.fetchall()
                
                if recent_payments:
                    df = pd.DataFrame(recent_payments, columns=["Amount Paid (Rs.)", "Payment Date", "Sale ID"])
                    df["Payment Date"] = pd.to_datetime(df["Payment Date"]).dt.strftime("%Y-%m-%d %I:%M %p")
                    df.index = range(1, len(df)+1)
                    df.index.name = "Sr. No."
                    st.table(df)
                    
                    total_customer_payments = sum([float(p[0]) for p in recent_payments])
                    st.info(f"💵 **Recent Payments Total:** Rs.{total_customer_payments:,.2f}")
                else:
                    st.info("🕵️ No recent payments found for this customer.")
        
        else:
            # ====================
            # INDIVIDUAL SALE PAYMENT MODE (Original Code)
            # ====================
            
            cursor.execute("""
                SELECT s.id, c.customer_name, s.sale_date, s.total_price, s.paid_amount, s.due_amount
                FROM sales s
                JOIN customers c ON s.customer_id = c.id
                WHERE s.credit_sale = TRUE AND s.due_amount > 0
                ORDER BY s.sale_date DESC
            """)
            credit_sales = cursor.fetchall()
            
            if not credit_sales:
                st.info("✅ All credit sales are fully paid!")
            else:
                # Selection options
                st.markdown("### 🧾 Select Individual Sale")
                options = {
                    f"🧾 ID {s[0]} | 👤 {s[1]} | 📅 {s[2]} | 💰 Total: Rs.{s[3]:,.2f} | ✅ Paid: Rs.{s[4]:,.2f} | ❌ Due: Rs.{s[5]:,.2f}":
                    s[0] for s in credit_sales
                }
                
                selected = st.selectbox("Select a Credit Sale to Record Payment", list(options.keys()))
                selected_sale_id = options[selected]
                
                # Payment input
                st.markdown("### 💳 Enter Payment Details")
                
                # Fetch the due amount for the selected sale
                cursor.execute("SELECT due_amount FROM sales WHERE id = %s", (selected_sale_id,))
                due_amount = cursor.fetchone()[0]
                
                payment_amount = Decimal(st.number_input(
                    f"Payment Amount (Rs.) - Max Due: Rs.{due_amount:,.2f}", 
                    min_value=0.00, 
                    max_value=float(due_amount),
                    step=10.00, 
                    format="%.2f"
                ))
                
                # Submit Payment button with validation
                if st.button("✅ Submit Sale Payment", key="individual_payment"):
                    if payment_amount <= 0:
                        st.warning("⚠️ Please enter a valid payment amount.")
                    elif payment_amount > due_amount:
                        st.warning("⚠️ Payment exceeds the due amount. Please enter a valid amount.")
                    else:
                        success = record_payment(sale_id=selected_sale_id, amount=payment_amount)
                        if success:
                            st.success("✅ Payment recorded successfully!")
                            st.balloons()
                        else:
                            st.error("❌ Failed to record payment.")
                
                # Fetch and show updated status
                cursor.execute("SELECT paid_amount, due_amount FROM sales WHERE id = %s", (selected_sale_id,))
                updated_sale = cursor.fetchone()
                
                if updated_sale:
                    paid, due = updated_sale
                    st.markdown(f"### 📊 Updated Payment Status")
                    st.success(f"**Paid:** Rs.{paid:,.2f} &nbsp;&nbsp;&nbsp;&nbsp; **Due:** Rs.{due:,.2f}")
                
                # Fetch payment history for this specific sale
                cursor.execute("""
                    SELECT amount, payment_date
                    FROM payments
                    WHERE sale_id = %s
                    ORDER BY payment_date DESC
                """, (selected_sale_id,))
                payments = cursor.fetchall()
                
                if payments:
                    st.markdown("### 📜 Payment History for This Sale")
                    df = pd.DataFrame(payments, columns=["Amount Paid (Rs.)", "Date"])
                    df["Date"] = pd.to_datetime(df["Date"]).dt.strftime("%Y-%m-%d %I:%M %p")
                    df.index = range(1, len(df)+1)
                    df.index.name = "Sr. No."
                    st.table(df)
                    
                    # Show total paid summary for this sale
                    total_paid = sum([float(p[0]) for p in payments])
                    st.success(f"💵 **Total Paid for This Sale:** Rs.{total_paid:,.2f}")
                else:
                    st.info("🕵️ No payments made for this sale yet.")
        
        conn.close()

    elif sub_menu == "All Invoices":
        st.title("All Credit Sale Invoices")
        
        # Get current user's role (assuming you have a function to get current user info)
        # You'll need to implement get_current_user() function in your user_auth.py
        current_user = get_current_user()  # This should return user info including role
        is_admin = current_user.get('role') == 'admin' if current_user else False
        
        # Add search functionality at the top
        col1, col2 = st.columns([3, 1])
        with col1:
            search_term = st.text_input("Search by Invoice ID or Customer Name")
        with col2:
            st.write("")  # For alignment
            st.write("")  # For alignment
        
        history = fetch_credit_sales_history()
        
        # Group by sale_id
        grouped_sales = {}
        for row in history:
            sale_id, product_name, quantity, sale_price, customer_name, sale_date, source, paid_amount, due_amount = row
            if sale_id not in grouped_sales:
                grouped_sales[sale_id] = {
                    "sale_id": sale_id,
                    "customer": customer_name,
                    "date": sale_date.strftime("%Y-%m-%d %H:%M:%S"),
                    "source": source,
                    "paid": float(paid_amount),
                    "due": float(due_amount),
                    "items": []
                }
            grouped_sales[sale_id]["items"].append({
                "product": product_name,
                "quantity": quantity,
                "sale_price": float(sale_price),
                "total": float(quantity) * float(sale_price)
            })

        # Filter results based on search term
        if search_term:
            filtered_sales = {
                k: v for k, v in grouped_sales.items() 
                if search_term.lower() in str(k).lower() or 
                search_term.lower() in v['customer'].lower()
            }
        else:
            filtered_sales = grouped_sales

        # Display each sale in an expander
        for sale_id, sale_data in filtered_sales.items():
            with st.expander(f"Invoice #{sale_id} - {sale_data['customer']} - {sale_data['date']}"):
                # Check if this invoice is in edit mode
                edit_mode_key = f"edit_mode_{sale_id}"
                if edit_mode_key not in st.session_state:
                    st.session_state[edit_mode_key] = False
                
                if not st.session_state[edit_mode_key]:
                    # Display mode (existing code)
                    st.markdown(f"**Customer:** {sale_data['customer']}")
                    st.markdown(f"**Date:** {sale_data['date']}")
                    st.markdown(f"**Source:** {sale_data['source']}")
                    st.markdown(f"**Paid:** Rs. {sale_data['paid']:.2f}")
                    st.markdown(f"**Due:** Rs. {sale_data['due']:.2f}")
                    
                    st.markdown("**Products:**")
                    for item in sale_data["items"]:
                        st.markdown(
                            f"- {item['product']} | Qty: {item['quantity']} | "
                            f"Unit Price: Rs. {item['sale_price']:.2f} | "
                            f"Total: Rs. {item['total']:.2f}"
                        )
                    
                    # Payment history
                    payments = fetch_payments_for_sale(sale_id)
                    if payments:
                        st.markdown("**Payments Made:**")
                        for amount, payment_date in payments:
                            st.write(f"- Rs. {float(amount):.2f} on {payment_date.strftime('%Y-%m-%d %I:%M %p')}")
                    
                    # Action buttons - Role-based access control
                    if is_admin:
                        # Admin can see both edit and download buttons
                        col1_action, col2_action = st.columns([1, 1])
                        with col1_action:
                            if st.button("✏️ Edit Invoice", key=f"edit_btn_{sale_id}"):
                                st.session_state[edit_mode_key] = True
                                # Initialize edit data
                                edit_data_key = f"edit_data_{sale_id}"
                                st.session_state[edit_data_key] = {
                                    "customer": sale_data['customer'],
                                    "paid": sale_data['paid'],
                                    "items": sale_data['items'].copy()
                                }
                                st.rerun()
                        
                        with col2_action:
                            # Generate PDF in memory (existing code)
                            pdf_data = {
                                "sale_id": sale_id,
                                "customer": sale_data['customer'],
                                "date": sale_data['date'],
                                "source": sale_data['source'],
                                "products": sale_data['items'],
                                "total_price": sum(item['total'] for item in sale_data['items']),
                                "paid_amount": sale_data['paid'],
                                "due_amount": sale_data['due']
                            }
                            
                            pdf = CreditSalePDF(customer_name=pdf_data['customer'], sale_id=pdf_data['sale_id'])
                            pdf.add_page()
                            pdf.add_sale_details(pdf_data)
                            
                            pdf_bytes = pdf.output(dest='S').encode('latin1')
                            st.download_button(
                                label="📄 Download Invoice",
                                data=pdf_bytes,
                                file_name=f"Credit_Invoice_{sale_id}.pdf",
                                mime="application/pdf",
                                key=f"download_{sale_id}"
                            )
                    else:
                        # Employee can only see download button (centered)
                        col1_center, col2_center, col3_center = st.columns([1, 1, 1])
                        with col2_center:
                            # Generate PDF in memory (existing code)
                            pdf_data = {
                                "sale_id": sale_id,
                                "customer": sale_data['customer'],
                                "date": sale_data['date'],
                                "source": sale_data['source'],
                                "products": sale_data['items'],
                                "total_price": sum(item['total'] for item in sale_data['items']),
                                "paid_amount": sale_data['paid'],
                                "due_amount": sale_data['due']
                            }
                            
                            pdf = CreditSalePDF(customer_name=pdf_data['customer'], sale_id=pdf_data['sale_id'])
                            pdf.add_page()
                            pdf.add_sale_details(pdf_data)
                            
                            pdf_bytes = pdf.output(dest='S').encode('latin1')
                            st.download_button(
                                label="📄 Download Invoice",
                                data=pdf_bytes,
                                file_name=f"Credit_Invoice_{sale_id}.pdf",
                                mime="application/pdf",
                                key=f"download_{sale_id}"
                            )
                
                else:
                    # Edit mode - Only accessible to admins
                    if is_admin:
                        st.markdown("### 📝 Edit Invoice")
                        edit_data_key = f"edit_data_{sale_id}"
                        
                        if edit_data_key in st.session_state:
                            edit_data = st.session_state[edit_data_key]
                            
                            # Customer editing
                            st.markdown("**Customer Information:**")
                            new_customer = st.text_input("Customer Name:", value=edit_data['customer'], key=f"edit_customer_{sale_id}")
                            edit_data['customer'] = new_customer
                            
                            # Items editing
                            st.markdown("**Edit Products:**")
                            
                            # Display current items for editing
                            items_to_remove = []
                            for i, item in enumerate(edit_data['items']):
                                with st.container():
                                    st.markdown(f"**Product {i+1}: {item['product']}**")
                                    col1, col2, col3 = st.columns([2, 1, 1])
                                    
                                    with col1:
                                        new_quantity = st.number_input(
                                            "Quantity:", 
                                            min_value=1, 
                                            value=item['quantity'], 
                                            key=f"edit_qty_{sale_id}_{i}"
                                        )
                                        edit_data['items'][i]['quantity'] = new_quantity
                                    
                                    with col2:
                                        new_price = st.number_input(
                                            "Unit Price:", 
                                            min_value=0.01, 
                                            value=item['sale_price'], 
                                            step=0.01,
                                            key=f"edit_price_{sale_id}_{i}"
                                        )
                                        edit_data['items'][i]['sale_price'] = new_price
                                        edit_data['items'][i]['total'] = new_quantity * new_price
                                    
                                    with col3:
                                        if st.button("🗑️ Remove", key=f"remove_item_{sale_id}_{i}"):
                                            items_to_remove.append(i)
                                            st.rerun()
                                    
                                    st.markdown(f"**Total: Rs. {new_quantity * new_price:.2f}**")
                                    st.markdown("---")
                            
                            # Remove items marked for removal
                            for i in reversed(items_to_remove):
                                edit_data['items'].pop(i)
                            
                            # Add new product functionality
                            st.markdown("**Add New Product:**")
                            with st.form(key=f"add_product_form_{sale_id}"):
                                col1, col2, col3 = st.columns([2, 1, 1])
                                with col1:
                                    new_product_name = st.text_input("Product Name:")
                                with col2:
                                    new_product_qty = st.number_input("Quantity:", min_value=1, value=1)
                                with col3:
                                    new_product_price = st.number_input("Unit Price:", min_value=0.01, value=1.0, step=0.01)
                                
                                if st.form_submit_button("➕ Add Product"):
                                    if new_product_name.strip():
                                        edit_data['items'].append({
                                            "product": new_product_name.strip(),
                                            "quantity": new_product_qty,
                                            "sale_price": new_product_price,
                                            "total": new_product_qty * new_product_price
                                        })
                                        st.success(f"Added {new_product_name}")
                                        st.rerun()
                            
                            # Payment editing
                            st.markdown("**Payment Information:**")
                            new_paid = st.number_input("Paid Amount:", min_value=0.0, value=edit_data['paid'], step=10.0, key=f"edit_paid_{sale_id}")
                            edit_data['paid'] = new_paid
                            
                            # Calculate new totals
                            new_total = sum(item['total'] for item in edit_data['items'])
                            new_due = new_total - new_paid
                            
                            st.markdown(f"**New Total: Rs. {new_total:.2f}**")
                            st.markdown(f"**New Due: Rs. {new_due:.2f}**")
                            
                            # Action buttons
                            col1_save, col2_save = st.columns([1, 1])
                            with col1_save:
                                if st.button("💾 Save Changes", key=f"save_changes_{sale_id}"):
                                    # Validate data
                                    if not edit_data['items']:
                                        st.error("Cannot save invoice without products!")
                                    elif not edit_data['customer'].strip():
                                        st.error("Customer name is required!")
                                    else:
                                        # Call the update function
                                        success = update_credit_sale(
                                            sale_id=sale_id,
                                            customer_name=edit_data['customer'],
                                            items=edit_data['items'],
                                            paid_amount=edit_data['paid']
                                        )
                                        
                                        if success:
                                            st.success("Invoice updated successfully!")
                                            st.session_state[edit_mode_key] = False
                                            # Clean up edit data
                                            if edit_data_key in st.session_state:
                                                del st.session_state[edit_data_key]
                                            st.rerun()
                                        else:
                                            st.error("Failed to update invoice!")
                            
                            with col2_save:
                                if st.button("❌ Cancel", key=f"cancel_edit_{sale_id}"):
                                    st.session_state[edit_mode_key] = False
                                    # Clean up edit data
                                    if edit_data_key in st.session_state:
                                        del st.session_state[edit_data_key]
                                    st.rerun()
                    else:
                        # If somehow an employee gets into edit mode, show error and exit
                        st.error("Access denied: Only administrators can edit invoices.")
                        st.session_state[edit_mode_key] = False
                        st.rerun()