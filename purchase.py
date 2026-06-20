import io
from shutil import Error
import streamlit as st
import pandas as pd
from database import *
from decimal import Decimal

from user_auth import has_module_access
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
# Function to handle payment addition
def add_payment(order_id, amount):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()

            # Check if the order_id exists in purchase_orders and get the total amount
            cursor.execute("""
                SELECT po.id, po.total_amount
                FROM purchase_orders po
                WHERE po.id = %s
            """, (order_id,))
            result = cursor.fetchone()
            cursor.fetchall()  # Fetch all remaining results

            if result:
                purchase_order_id = result[0]  # purchase_order_id from purchase_orders
                total_amount = Decimal(result[1])  # Ensure this is a Decimal value
                # print(f"Found Purchase Order ID: {purchase_order_id}, Total Amount: {total_amount:.2f}")
            else:
                st.error(f"❌ Purchase Order ID #{order_id} not found in purchase_orders.")
                return False

            # Fetch the corresponding purchase_id from purchases table using order_id
            cursor.execute("""
                SELECT p.id
                FROM purchases p
                WHERE p.order_id = %s
            """, (purchase_order_id,))
            purchase_result = cursor.fetchone()
            cursor.fetchall()  # Fetch all remaining results

            if purchase_result:
                purchase_id = purchase_result[0]
                # print(f"Found Purchase ID: {purchase_id}")
            else:
                st.error(f"❌ Purchase ID not found for Order ID #{order_id}.")
                return False

            # Calculate the total payments made for this purchase
            cursor.execute("""
                SELECT SUM(vp.amount)
                FROM vendor_payments vp
                WHERE vp.purchase_id = %s
            """, (purchase_id,))
            payment_result = cursor.fetchone()
            cursor.fetchall()  # Fetch all remaining results

            total_paid = Decimal(payment_result[0]) if payment_result[0] else Decimal(0)
            due_amount = total_amount - total_paid
            # print(f"Total Paid: Rs.{total_paid:.2f}, Due Amount: Rs.{due_amount:.2f}")

            # Ensure the amount is passed as a Decimal to avoid float issues
            amount = Decimal(amount)

            if amount > due_amount:
                st.error("❌ Payment exceeds the due amount.")
                return False

            # Insert the payment record into vendor_payments
            cursor.execute("""
                INSERT INTO vendor_payments (purchase_id, amount, due_amount)
                VALUES (%s, %s, %s)
                """, (purchase_id, amount, due_amount - amount))

            conn.commit()
            # print(f"Payment of Rs.{amount} recorded for Order ID #{order_id}.")

            # Recalculate the outstanding balance after payment
            new_due_amount = due_amount - amount
            # print(f"Updated Due Amount for Order ID #{order_id}: Rs.{new_due_amount:.2f}")
            
            return new_due_amount  # Return the updated due amount
        except Exception as e:
            print(f"Error adding payment: {e}")
            conn.rollback()
            st.error("❌ An error occurred while processing the payment.")
            return False
        finally:
            conn.close()
    return False

# Get payment history for a purchase
def get_payment_history(order_id):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            
            # First, find all purchase_ids associated with the order_id
            cursor.execute("""
                SELECT p.id
               FROM purchases p
               WHERE p.order_id = %s
            """, (order_id,))
            purchase_ids = [row[0] for row in cursor.fetchall()]

            if not purchase_ids:
                print(f"❌ No Purchase IDs found for Order ID #{order_id}.")
                return []

            # Now, fetch the payment history for all purchase_ids
            # Create a string of placeholders for the SQL query
            placeholders = ', '.join(['%s'] * len(purchase_ids))
            cursor.execute(f"""
                SELECT vp.id, vp.amount, vp.due_amount, vp.payment_date 
                FROM vendor_payments vp
                WHERE vp.purchase_id IN ({placeholders})
                ORDER BY vp.payment_date DESC
            """, purchase_ids)
            payments = cursor.fetchall()
            return payments
        except Exception as e:
            print(f"Error fetching payment history: {e}")
            return []
        finally:
            conn.close()
    return []

# Get outstanding balance for a purchase
def get_outstanding_balance(order_id):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()

            # Get the total amount from purchase_orders
            cursor.execute("""
                SELECT total_amount
                FROM purchase_orders
                WHERE id = %s
            """, (order_id,))
            result = cursor.fetchone()
            if result:
                total_amount = result[0]
            else:
                total_amount = 0  # Default to 0 if no result found

            # Get the total payments made
            cursor.execute("""
                SELECT COALESCE(SUM(amount), 0) 
                FROM vendor_payments 
                WHERE purchase_id IN (
                    SELECT id
                    FROM purchases
                    WHERE order_id = %s
                )
            """, (order_id,))
            payment_result = cursor.fetchone()
            total_paid = payment_result[0] if payment_result else 0

            # Calculate the outstanding balance
            outstanding_balance = total_amount - total_paid

            
            return outstanding_balance
        except Exception as e:
            print(f"Error calculating outstanding balance: {e}")
            return 0
        finally:
            conn.close()
    return 0



# Fetch all products including cost price
def fetch_products():
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, name, stock, cost_price FROM products")  # Fetch cost_price
        products = cursor.fetchall()
        conn.close()
        return products
    return []

# Fetch purchase history
def fetch_grouped_purchase_orders():
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor(dictionary=True)
        query = """
        SELECT 
            po.id AS order_id,
            GROUP_CONCAT(pr.name ORDER BY pr.name SEPARATOR ', ') AS products,
            GROUP_CONCAT(p.quantity ORDER BY pr.name SEPARATOR ', ') AS quantities,
            ROUND(SUM(p.quantity * pr.cost_price), 2) AS total_amount,
            v.name AS vendor,
            MAX(po.order_date) AS date
        FROM purchase_orders po
        JOIN purchases p ON po.id = p.order_id
        JOIN products pr ON p.product_id = pr.id
        JOIN vendors v ON po.vendor_id = v.id
        GROUP BY po.id
        ORDER BY po.order_date DESC
        """
        cursor.execute(query)
        result = cursor.fetchall()
        conn.close()
        return result
    return []


def create_purchase_order(vendor_id, items):
    """Create a purchase order with multiple items"""
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            
            # Calculate total amount
            total_amount = sum(item['quantity'] * item['cost_price'] for item in items)
            print(f"Total amount: {total_amount}")
            
            # Create the purchase order
            cursor.execute("""
                INSERT INTO purchase_orders (vendor_id, total_amount, order_date)
                VALUES (%s, %s, NOW())
            """, (vendor_id, total_amount))
            order_id = cursor.lastrowid
            print(f"Order ID: {order_id}")
            
            # Add all items to purchases table
            for item in items:
                print(f"Adding item: {item}")
                cursor.execute("""
                    INSERT INTO purchases (product_id, vendor_id, quantity, order_id)
                    VALUES (%s, %s, %s, %s)
                """, (item['product_id'], vendor_id, item['quantity'], order_id))
                
                # Update product stock
                cursor.execute("""
                    UPDATE products 
                    SET stock = stock + %s
                    WHERE id = %s
                """, (item['quantity'], item['product_id']))
            
            conn.commit()
            return order_id
        except Exception as e:
            conn.rollback()
            print(f"Error creating purchase order: {e}")
            return None
        finally:
            conn.close()
    return None


def fetch_purchase_orders_by_vendor(vendor_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    query = """
        SELECT 
            p.order_id,
            p.purchase_date,
            GROUP_CONCAT(pr.name SEPARATOR ', ') AS products,
            GROUP_CONCAT(p.quantity SEPARATOR ', ') AS quantities,
            SUM(pr.cost_price * p.quantity) AS total_amount
        FROM purchases p
        JOIN products pr ON p.product_id = pr.id
        WHERE p.vendor_id = %s
        GROUP BY p.order_id, p.purchase_date
        ORDER BY p.purchase_date DESC
    """
    
    cursor.execute(query, (vendor_id,))
    results = cursor.fetchall()
    conn.close()
    return results



def get_total_paid(purchase_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT SUM(amount) FROM vendor_payments WHERE purchase_id = %s", (purchase_id,))
    result = cursor.fetchone()
    conn.close()
    # Handle None result and return Decimal(0) if no payments found
    return Decimal(result[0] if result[0] is not None else 0.0) 



def get_vendor_id_by_name(vendor_name):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM vendors WHERE name = %s", (vendor_name,))
    result = cursor.fetchone()
    conn.close()
    return result[0] if result else None


# Purchase Module UI
def purchase_page():
    st.sidebar.title("ALIF ERP")
    if st.button("Back to Home"):
        go_to_page("Home")
    # st.sidebar.title("Purchase Module 🛒")
    sub_menu = st.sidebar.selectbox("Select Submenu", ["Purchase History", "Purchase Products",  "Manage Vendors","Update Payments", "Vendor Ledger"])

    # Inside your purchase_page function, modify the "Purchase Products" block to behave like a cart

    if sub_menu == "Purchase Products":
        st.header("Purchase Products")

        # Fetch products and vendors
        products = fetch_products()
        vendors = fetch_vendors()

        if not products:
            st.warning("No products found in inventory.")
            return

        if not vendors:
            st.warning("No vendors found.")
            return

        # Session state to hold cart
        if "purchase_cart" not in st.session_state:
            st.session_state.purchase_cart = []

        # --- Vendor Selection (applies to whole cart) ---
        vendor_options = {v[1]: v[0] for v in vendors}
        selected_vendor_name = st.selectbox("Select Vendor", list(vendor_options.keys()))
        selected_vendor_id = vendor_options[selected_vendor_name]

        # --- Product Selection ---
        col1, col2 = st.columns([2, 1])
        with col1:
            product_options = {f"{p[1]} (Stock: {p[2]}, Cost: Rs.{p[3]:,.2f})": (p[0], p[3]) for p in products}
            selected_product = st.selectbox("Select Product", list(product_options.keys()))
        with col2:
            quantity = st.number_input("Quantity", min_value=1, step=1, key="purchase_qty")

        # Add to Cart
        if st.button("🛒 Add to Cart"):
            product_id, cost_price = product_options[selected_product]
            product_name = selected_product.split("(")[0].strip()
            st.session_state.purchase_cart.append({
                "product_id": product_id,
                "product_name": product_name,
                "quantity": quantity,
                "cost_price": cost_price
            })
            st.success(f"Added {quantity} x {product_name} to cart")

        # --- Show Cart Items ---
        if st.session_state.purchase_cart:
            st.subheader("🧺 Purchase Cart")
            cart_df = pd.DataFrame(st.session_state.purchase_cart)
            cart_df["Total"] = cart_df["quantity"] * cart_df["cost_price"]
            st.table(cart_df)

            total_amount = cart_df["Total"].sum()
            st.markdown(f"### 🧾 Total Purchase Amount: Rs. {total_amount:,.2f}")


            # Replace this section in your "Purchase Products" block:
            # Finalize Purchase Button - Modified version
            if st.button("✅ Finalize Purchase"):
                if not st.session_state.purchase_cart:
                    st.warning("Your cart is empty!")
                    return
                    
                # Use the new purchase order method
                order_id = create_purchase_order(
                    vendor_id=selected_vendor_id,
                    items=st.session_state.purchase_cart
                )
                
                if order_id:
                    st.success(f"✅ Purchase Order #{order_id} created successfully!")
                    
                    # Show order summary
                    st.subheader("Purchase Order Summary")
                    order_df = pd.DataFrame(st.session_state.purchase_cart)
                    order_df['Total'] = order_df['quantity'] * order_df['cost_price']
                    st.table(order_df)
                    
                    total_amount = order_df['Total'].sum()
                    st.markdown(f"### 🧾 Total Order Amount: Rs. {total_amount:,.2f}")
                    
                    # Clear the cart
                    st.session_state.purchase_cart.clear()
                else:
                    st.error("❌ Failed to create purchase order. Please try again.")


    elif sub_menu == "Purchase History":
        st.header("Purchase History")
        st.write("Here is the list of all past purchases.")

        # ✅ Fetch grouped purchase history
        purchases = fetch_grouped_purchase_orders()

        if not purchases:
            st.warning("No purchase records found.")
        else:
            # Convert to DataFrame
            purchases_df = pd.DataFrame(purchases)

            # Rename columns for display
            purchases_df.rename(columns={
                "order_id": "PURCHASE ID",
                "products": "PRODUCTS",
                "quantities": "QUANTITIES",
                "total_amount": "TOTAL AMOUNT",
                "vendor": "VENDOR",
                "date": "DATE"
            }, inplace=True)

            # Convert 'DATE' column to datetime
            purchases_df["DATE"] = pd.to_datetime(purchases_df["DATE"])

            # 🌙 Format date in 12-hour format
            purchases_df["DATE_STR"] = purchases_df["DATE"].dt.strftime("%Y-%m-%d %I:%M %p")

            # 👉 Show filter options
            filter_option = st.selectbox("Select Filter", ["All Time", "Last 30 Days", "Month Wise", "Week Wise", "Day Wise"])

            filtered_df = purchases_df.copy()  # Work on a copy

            if filter_option == "Last 30 Days":
                date_30_days_ago = pd.Timestamp.today() - pd.Timedelta(days=30)
                filtered_df = filtered_df[filtered_df["DATE"] >= date_30_days_ago]
                st.write(f"Showing purchases from the last 30 days: {date_30_days_ago.date()} to {pd.Timestamp.today().date()}")

            elif filter_option == "Month Wise":
                month = st.selectbox("Select Month", [
                    "January", "February", "March", "April", "May", "June",
                    "July", "August", "September", "October", "November", "December"
                ])
                month_number = pd.to_datetime(month, format='%B').month
                filtered_df = filtered_df[filtered_df["DATE"].dt.month == month_number]
                st.write(f"Showing purchases for {month}")

            elif filter_option == "Week Wise":
                start_of_week = pd.Timestamp.today() - pd.Timedelta(days=pd.Timestamp.today().weekday())
                end_of_week = start_of_week + pd.Timedelta(days=6)
                filtered_df = filtered_df[(filtered_df["DATE"] >= start_of_week) & (filtered_df["DATE"] <= end_of_week)]
                st.write(f"Showing purchases for the week: {start_of_week.date()} to {end_of_week.date()}")

            elif filter_option == "Day Wise":
                today = pd.Timestamp.today().normalize()
                filtered_df = filtered_df[filtered_df["DATE"].dt.date == today.date()]
                st.write(f"Showing purchases for today: {today.date()}")

            # 🔍 Search bar for product names
            search_query = st.text_input("Search for a product", "").strip().lower()
            if search_query:
                filtered_df = filtered_df[filtered_df["PRODUCTS"].str.lower().str.contains(search_query, na=False)]

            # ➕ Calculate totals
            total_quantity = 0
            for qlist in filtered_df["QUANTITIES"]:
                qty = [int(q.strip()) for q in qlist.split(",") if q.strip().isdigit()]
                total_quantity += sum(qty)

            total_cost = filtered_df["TOTAL AMOUNT"].sum()

            # Display the filtered table with formatted date
            display_df = filtered_df.drop(columns=["DATE"]).copy()
            display_df.rename(columns={"DATE_STR": "DATE"}, inplace=True)
            st.table(display_df)

            # Show totals
            st.subheader(f"Total Quantity Purchased: {total_quantity}")
            st.subheader(f"Total Cost of Purchases: Rs. {total_cost:,.2f}")

    elif sub_menu == "Manage Vendors":
        st.header("Manage Vendors")

        # Fetch and display vendors
        vendors = fetch_vendors()
        if vendors:
            for vendor in vendors:
                with st.expander(f"📌 {vendor[1]} ({vendor[2]})"):
                    st.write(f"**Services/Products:** {vendor[3]}")
                    if st.button(f"❌ Delete {vendor[1]}", key=f"delete_{vendor[0]}"):
                        delete_vendor(vendor[0])
                        st.rerun()
        else:
            st.write("No vendors found.")

        # Add a new vendor
        st.subheader("Add New Vendor")
        name = st.text_input("Vendor Name")
        phone = st.text_input("Phone Number")
        service_products = st.text_area("Service/Products")

        if st.button("Add Vendor"):
            if name and phone and service_products:
                add_vendor(name, phone, service_products)
                st.success(f"Vendor '{name}' added successfully! ✅")
                st.rerun()
            else:
                st.error("Please fill in all fields.")

                
    # UI Code for Updating Payment and Showing the Outstanding Balance
    if sub_menu == "Update Payments":
        st.header("💵 Update Vendor Payments")

        purchase_orders = fetch_grouped_purchase_orders()

        if not purchase_orders:
            st.warning("No purchase records found.")
            return

        # ✅ Define purchase_options before using it
        purchase_options = {}

        # ✅ Only include purchase orders with due amount > 1
        for po in purchase_orders:
            order_id = po['order_id']
            vendor = po['vendor']
            products = po['products']
            date = po['date'].strftime("%Y-%m-%d")
            total = po['total_amount']
            due = get_outstanding_balance(order_id)

            if due > 1:
                label = f"[#{order_id}] {vendor} - {products} | {date} | Rs.{due:,.0f} due"
                purchase_options[label] = order_id

        # ✅ Check if anything was added
        if not purchase_options:
            st.success("🎉 All purchase orders are fully paid! No outstanding payments.")
            return

        # ✅ Display dropdown
        st.subheader("📌 Select a Purchase Order")
        selected_label = st.selectbox("Search or select purchase", list(purchase_options.keys()))
        order_id = purchase_options[selected_label]

        # --- Summary Display ---
        total_amount = next((po['total_amount'] for po in purchase_orders if po['order_id'] == order_id), 0.0)
        outstanding_balance = get_outstanding_balance(order_id)

        st.markdown("### 🧾 Purchase Summary")
        st.markdown(f"""
            <div style='
                background-color: #f4f4f8;
                padding: 20px;
                border-radius: 12px;
                border: 1px solid #ddd;
                font-size: 16px;
                line-height: 1.7;
            '>
                <b>Purchase ID:</b> #{order_id}<br>
                <b>Total Amount:</b> Rs.{total_amount:,.2f}<br>
                <b>Outstanding Balance:</b> <span style='color: #d11a2a;'>Rs.{outstanding_balance:,.2f}</span>
            </div>
        """, unsafe_allow_html=True)

        # --- Payment History ---
        payment_history = get_payment_history(order_id)
        if payment_history:
            st.subheader("📜 Payment History")
            payment_df = pd.DataFrame(payment_history, columns=["Payment ID", "Amount Paid", "Due Amount", "Date"])
            payment_df['Date'] = pd.to_datetime(payment_df['Date']).dt.strftime("%Y-%m-%d")
            st.table(payment_df)
        else:
            st.info("No payments recorded yet.")

        # --- Add Payment Form ---
        st.header("Add New Payment")
        with st.form("payment_form"):
            amount = st.number_input(
                "Enter Amount to Pay",
                min_value=0.0,
                max_value=float(outstanding_balance),
                step=100.00,
                format="%.2f"
            )
            submit_button = st.form_submit_button("💾 Record Payment")

            if submit_button and amount > 0:
                new_outstanding_balance = add_payment(order_id, amount)

                if new_outstanding_balance is not False:
                    st.success("✅ Payment recorded successfully!")

                    st.markdown(f"""
                        <div style='
                            background-color: #f4f4f8;
                            padding: 20px;
                            border-radius: 12px;
                            border: 1px solid #ddd;
                            font-size: 16px;
                            line-height: 1.7;
                        '>
                            <b>Purchase ID:</b> #{order_id}<br>
                            <b>Total Amount:</b> Rs.{total_amount:,.2f}<br>
                            <b>Outstanding Balance:</b> <span style='color: #28a745;'>Rs.{new_outstanding_balance:,.2f}</span>
                        </div>
                    """, unsafe_allow_html=True)

                    st.rerun()
                else:
                    st.error("❌ Failed to record payment.")



    # 5th Submenu Vendor ledger
    elif sub_menu == "Vendor Ledger":
        st.header("Vendor Ledger")

        # Fetch vendor list
        vendors = fetch_vendors()
        if not vendors:
            st.warning("No vendors found.")
        else:
            vendor_dict = {f"{v[1]} ({v[2]})": v[0] for v in vendors}  # v[0] is id

            selected_vendor_label = st.selectbox("Select a Vendor", list(vendor_dict.keys()))
            selected_vendor = vendor_dict[selected_vendor_label]  # This will now be the vendor_id

            show_only_due = st.checkbox("Show Only Pending Dues")

            # Fetch all purchase orders for this vendor
            vendor_purchases = fetch_purchase_orders_by_vendor(selected_vendor)

            if not vendor_purchases:
                st.info(f"No purchases found for {selected_vendor_label}.")
            else:
                any_displayed = False
                for po in vendor_purchases:
                    order_id = po['order_id']
                    products = po['products']
                    quantities = po['quantities']
                    total_amount = Decimal(po['total_amount'])
                    date = po['purchase_date'].strftime("%Y-%m-%d %I:%M %p")

                    # Fetch payment history and calculate paid amount
                    payments = get_payment_history(order_id)
                    paid_amount = sum(payment[1] for payment in payments) if payments else 0.0
                    due_amount = total_amount - Decimal(paid_amount)

                    if show_only_due and due_amount <= 0:
                        continue  # Skip fully paid orders if the checkbox is enabled

                    any_displayed = True
                    due_color = 'green' if due_amount == 0.00 else 'red'

                    expander_title = f"**📦 PURCHASE ORDER ID: #{order_id} - {products} | 💰 Total: Rs. {total_amount:,.2f} | ✅ Paid: Rs. {paid_amount:,.2f} | ❗ Due: Rs. {due_amount:,.2f}**"            
                    with st.expander(expander_title):

                        expander_id = f"expander_{order_id}"

                        st.markdown(f"""
                            <style>
                            #{expander_id}-toggle {{
                                cursor: pointer;
                                font-size: 20px;
                                font-weight: bold;
                                padding: 10px;
                                background-color: #f0f2f6;
                                border-radius: 8px;
                                border: 1px solid #ccc;
                                margin-bottom: 5px;
                            }}
                            #{expander_id}-content {{
                                display: none;
                                margin-top: 10px;
                                padding: 15px;
                                background-color: #f9f9f9;
                                border-left: 5px solid #1f77b4;
                                border-radius: 10px;
                                font-size: 16px;
                            }}
                            </style>
                            <script>
                            function toggle_{order_id}() {{
                                var content = document.getElementById("{expander_id}-content");
                                content.style.display = content.style.display === "none" ? "block" : "none";
                            }}
                            </script>

                            <div id="{expander_id}-toggle" onclick="toggle_{order_id}()">
                                📦 PURCHASE ORDER ID: #{order_id} - {products} | 💰 Total: Rs. {total_amount:,.2f} | ✅ Paid: Rs. {paid_amount:,.2f} | ❗ Due: Rs. {due_amount:,.2f}
                            </div>
                            <div id="{expander_id}-content">
                                <b>Purchase ID:</b> #{order_id}<br>
                                <b>Date:</b> {date}<br>
                                <b>Products:</b> {products}<br>
                                <b>Quantities:</b> {quantities}<br>
                                <b>Total Amount:</b> Rs. {total_amount:,.2f}<br>
                                <b>Paid:</b> Rs. {paid_amount:,.2f}<br>
                                <b>Due:</b> <span style='color: {due_color};'>Rs. {due_amount:,.2f}</span>
                            </div>
                        """, unsafe_allow_html=True)

                        if payments:
                            st.markdown("**📜 Payment History:**")
                            payment_df = pd.DataFrame(payments, columns=["Payment ID", "Amount Paid", "Due Amount", "Date"])
                            payment_df["Date"] = pd.to_datetime(payment_df["Date"]).dt.strftime("%Y-%m-%d %I:%M %p")
                            st.table(payment_df)
                        else:
                            st.info("No payments recorded for this purchase. Record in Update Payments menu.")

                if not any_displayed:
                    st.info("✅ No pending dues for this vendor.")





        from fpdf import FPDF
        import tempfile
        import os

        # PDF Class definition
        # PDF Class definition with blue/white theme
        # PDF Class definition with matching theme to customer sales history
        class PDF(FPDF):
            def __init__(self):
                super().__init__(orientation='L', unit='mm', format='A4')  # Changed to landscape like customer history
                self.page_width = 297  # A4 Landscape width
                self.left_margin = 10
                self.right_margin = 10
                self.set_auto_page_break(auto=True, margin=15)

                # Theme Colors - matched with customer sales history
                self.theme_color = (54, 95, 145)  # Main blue color
                self.alt_row_color = (240, 240, 240)  # Even row color

            def header(self):
                import os
                logo_path = "static/wall_master.jpg"
                logo_width = 30
                logo_height = 15

                # Header background - matching customer sales history
                self.set_fill_color(*self.theme_color)
                self.rect(0, 0, self.page_width, 25, style='F')

                if os.path.exists(logo_path):
                    try:
                        self.image(logo_path, x=self.left_margin, y=5, w=logo_width, h=logo_height)
                    except RuntimeError as e:
                        print(f"Error loading image: {e}")

                self.set_text_color(255, 255, 255)
                self.set_font('Arial', 'B', 16)
                self.set_xy(self.left_margin + logo_width + 5, 8)
                self.cell(0, 8, "WALL MASTER", ln=True)

                self.set_font('Arial', '', 11)
                self.set_x(self.left_margin + logo_width + 5)
                self.cell(0, 8, f"Vendor Purchase Ledger - {vendor_name}", ln=True)

                self.set_text_color(0, 0, 0)
                self.ln(5)

            def footer(self):
                self.set_y(-15)
                self.set_font("Arial", "I", 8)
                self.set_text_color(100, 100, 100)
                self.cell(0, 10, f"Page {self.page_no()} - Generated on {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", 0, 0, "C")

            def vendor_info(self, vendor_name, phone):
                self.set_font("Arial", "I", 11)
                self.set_text_color(*self.theme_color)
                self.cell(0, 10, f"Vendor: {vendor_name} | Phone: {phone}", ln=True)
                self.ln(3)

            def add_purchase_entry(self, po, payments):
                # Purchase header
                self.set_font("Arial", "B", 10)
                self.set_text_color(*self.theme_color)
                self.cell(0, 8, f"Purchase ID: #{po['order_id']} | Date: {po['purchase_date'].strftime('%Y-%m-%d %I:%M %p')}", ln=True)

                self.set_font("Arial", "", 9)
                self.set_text_color(0, 0, 0)
                self.cell(0, 6, f"Vendor: {vendor_name}", ln=True)
                self.cell(0, 6, f"Products: {po['products']}", ln=True)
                self.cell(0, 6, f"Quantities: {po['quantities']}", ln=True)

                paid_amount = sum(p[1] for p in payments) if payments else 0
                total_amount = float(po['total_amount'])
                due_amount = total_amount - float(paid_amount)

                self.cell(0, 6, f"Total: Rs. {total_amount:,.2f} | Paid: Rs. {paid_amount:,.2f} | Due: Rs. {due_amount:,.2f}", ln=True)
                self.ln(2)

                # Payment history table
                if payments:
                    self.set_font("Arial", "B", 9)
                    self.set_fill_color(*self.theme_color)
                    self.set_text_color(255, 255, 255)
                    
                    headers = ["Date", "Amount Paid (Rs.)", "Remaining Due (Rs.)", "Note"]
                    col_widths = [70, 70, 70, 67]
                    
                    for i, header in enumerate(headers):
                        self.cell(col_widths[i], 8, header, border=1, align="C", fill=True)
                    self.ln()

                    self.set_font("Arial", "", 9)
                    self.set_text_color(0, 0, 0)
                    
                    running_due = total_amount
                    
                    for i, p in enumerate(payments):
                        is_even = i % 2 == 0
                        bg_color = self.alt_row_color if is_even else (255, 255, 255)
                        self.set_fill_color(*bg_color)
                        
                        # Format date
                        payment_date = p[3].strftime('%Y-%m-%d %I:%M %p')
                        payment_amount = f"Rs. {p[1]:,.2f}"
                        remaining_due = f"Rs. {p[2]:,.2f}"
                        note = "Follow-up Payment" if i > 0 else "Initial Payment"
                        
                        row_data = [payment_date, payment_amount, remaining_due, note]
                        
                        for j, val in enumerate(row_data):
                            self.cell(col_widths[j], 8, val, border=1, fill=True)
                        self.ln()
                else:
                    self.set_font("Arial", "I", 9)
                    self.cell(0, 8, "No payments recorded.", ln=True)

                self.ln(6)


        # Get vendor details
        vendor_name, phone = selected_vendor_label.split(" (")
        phone = phone.rstrip(")")

        # Check if PDF has already been generated
        if 'pdf_generated' not in st.session_state:
            pdf = PDF()
            pdf.add_page()
            pdf.vendor_info(vendor_name, phone)

            # Calculate grand totals
            grand_total = 0
            grand_paid = 0
            grand_due = 0

            for po in vendor_purchases:
                order_id = po['order_id']
                payments = get_payment_history(order_id)
                paid = sum(p[1] for p in payments) if payments else 0
                total = po['total_amount']
                grand_total += float(total)
                grand_paid += float(paid)
                grand_due += float(total) - float(paid)

            # Add purchase entries
            for po in vendor_purchases:
                payments = get_payment_history(po['order_id'])
                pdf.add_purchase_entry(po, payments)

            # Summary Section - matching customer sales history style
            pdf.set_font("Arial", "B", 11)
            pdf.set_fill_color(245, 245, 245)
            pdf.set_text_color(0)
            pdf.cell(0, 8, f"Total Purchases: Rs. {grand_total:,.2f}", ln=True, fill=True)
            pdf.set_text_color(255, 0, 0) if grand_due > 0 else pdf.set_text_color(0, 128, 0)
            pdf.cell(0, 8, f"Total Due: Rs. {grand_due:,.2f}", ln=True, fill=True)
            pdf.set_text_color(0)

            # Export as downloadable PDF
            pdf_buffer = io.BytesIO()
            pdf_output = pdf.output(dest='S').encode('latin-1')
            pdf_buffer.write(pdf_output)
            pdf_buffer.seek(0)

            # Store PDF in session state
            st.session_state.pdf_generated = pdf_buffer

        # If the PDF is already generated, display the download button
        if 'pdf_generated' in st.session_state:
            st.download_button(
                label="Download Vendor Ledger PDF",
                data=st.session_state.pdf_generated,
                file_name=f"{vendor_name}_Vendor_Ledger.pdf",
                mime="application/pdf"
            )
            
            # Clean up
            del st.session_state.pdf_generated


# Run the page function
if __name__ == "__main__":
    purchase_page()