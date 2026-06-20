
from decimal import Decimal
from io import BytesIO
import barcode
import mysql.connector
from mysql.connector import Error
from datetime import datetime, timedelta
from openpyxl import Workbook
import pandas as pd
from sqlalchemy import create_engine
import streamlit as st
import barcode
from barcode.writer import ImageWriter
from barcode import get_barcode_class
import os
from PIL import Image

# ─── Database connection details ────────────────────────────────────────────
DB_HOST = "localhost"
DB_USERNAME = "my_user"
DB_PASSWORD = "ashiq"
DB_NAME = "streamlit_branch"   # main / branch DB


# ─── DB routing: trial users get their own database ─────────────────────────

def determine_user_database():
    """Route trial users to user_{id}_db; all other roles use streamlit_branch."""
    if 'user' in st.session_state and st.session_state.user:
        role = st.session_state.user.get('role', '')
        user_id = st.session_state.user.get('user_id')
        if role == 'trial' and user_id:
            return f"user_{user_id}_db"
    return DB_NAME


def get_initial_db_connection():
    """Always connects to streamlit_branch (for auth and trial registration)."""
    try:
        conn = mysql.connector.connect(
            host=DB_HOST,
            user=DB_USERNAME,
            password=DB_PASSWORD,
            database=DB_NAME
        )
        if conn.is_connected():
            return conn
    except Error as e:
        print(f"Initial DB connection error: {e}")
    return None


def get_db_connection():
    """Connect to the correct database for the currently logged-in user."""
    try:
        db_name = determine_user_database()
        conn = mysql.connector.connect(
            host=DB_HOST,
            user=DB_USERNAME,
            password=DB_PASSWORD,
            database=db_name
        )
        if conn.is_connected():
            return conn
    except Error as e:
        if "Unknown database" in str(e) and determine_user_database() != DB_NAME:
            st.error("Your trial period has expired or the trial database is missing.")
            return None
        print(f"DB connection error: {e}")
    return None


# ─── Branch management ───────────────────────────────────────────────────────

def fetch_branches():
    conn = get_initial_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT id, name, location FROM branches")
            branches = cursor.fetchall()
            return branches
        except Error as e:
            print(f"Error fetching branches: {e}")
            return []
        finally:
            conn.close()
    return []


def add_branch(name, location):
    conn = get_initial_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            cursor.execute("INSERT INTO branches (name, location) VALUES (%s, %s)", (name, location))
            conn.commit()
            return True, "Branch added successfully."
        except Error as e:
            print(f"Error adding branch: {e}")
            return False, "Failed to add branch."
        finally:
            conn.close()
    return False, "Database connection error."


def update_branch(branch_id, new_name, new_location=None):
    conn = get_initial_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE branches SET name = %s, location = %s WHERE id = %s",
                (new_name, new_location, branch_id)
            )
            conn.commit()
            return True, "Branch updated successfully."
        except Error as e:
            print(f"Error updating branch: {e}")
            return False, "Failed to update branch."
        finally:
            conn.close()
    return False, "Database connection failed."


def delete_branch(branch_id):
    conn = get_initial_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM branches WHERE id = %s", (branch_id,))
            conn.commit()
            return True, "Branch deleted successfully."
        except Error as e:
            print(f"Error deleting branch: {e}")
            return False, "Failed to delete branch."
        finally:
            conn.close()
    return False, "Database connection failed."


# ─── Activity logs ───────────────────────────────────────────────────────────

def save_activity_log(activity_description, ip_address, branch_id=None):
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        try:
            cursor.execute(
                "INSERT INTO activity_logs (activity_description, ip_address, branch_id) VALUES (%s, %s, %s)",
                (activity_description, ip_address, branch_id)
            )
            conn.commit()
        finally:
            cursor.close()
            conn.close()


def fetch_activity_logs(branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor(dictionary=True)
            branch_filter = f" AND branch_id = {branch_id}" if branch_id else ""
            cursor.execute(f"SELECT * FROM activity_logs WHERE 1=1 {branch_filter} ORDER BY activity_time DESC")
            logs = cursor.fetchall()
            return logs
        except Error as e:
            print(f"Error fetching activity logs: {e}")
            return []
        finally:
            conn.close()
    return []


# ─── Barcode generation (improved, from erp/) ───────────────────────────────

def generate_barcode(product_id, product_name):
    """Generate EAN-13 barcode — pads product_id to 12 digits."""
    try:
        os.makedirs("barcodes", exist_ok=True)
        barcode_format = get_barcode_class('ean13')
        product_id = int(product_id)
        barcode_data = f"{product_id:012d}"
        barcode_image = barcode_format(barcode_data, writer=ImageWriter())
        clean_name = "".join(c for c in product_name if c.isalnum() or c in (' ', '-', '_')).rstrip()
        clean_name = clean_name.replace(' ', '_')
        barcode_filename = f"{clean_name}_barcode"
        barcode_path = f"barcodes/{barcode_filename}"
        barcode_image.save(barcode_path)
        return f"{barcode_path}.png"
    except Exception as e:
        print(f"Error generating barcode: {e}")
        return None


def update_product_barcode(product_id, barcode_path, branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            if branch_id:
                cursor.execute(
                    "UPDATE products SET barcode_url = %s WHERE id = %s AND branch_id = %s",
                    (str(barcode_path), int(product_id), branch_id)
                )
            else:
                cursor.execute(
                    "UPDATE products SET barcode_url = %s WHERE id = %s",
                    (str(barcode_path), int(product_id))
                )
            conn.commit()
            return True
        except Exception as e:
            print(f"Error updating product barcode: {e}")
            return False
        finally:
            cursor.close()
            conn.close()
    return False


def get_product_by_barcode(barcode_data, branch_id=None):
    """Get product by EAN-13 barcode; extracts product_id from first 12 digits."""
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            barcode_clean = str(barcode_data).strip()
            if len(barcode_clean) == 13:
                product_id_str = barcode_clean[:12]
                product_id = int(product_id_str.lstrip('0')) if product_id_str.lstrip('0') else 0
            elif len(barcode_clean) == 12:
                product_id = int(barcode_clean.lstrip('0')) if barcode_clean.lstrip('0') else 0
            else:
                product_id = int(barcode_clean) if barcode_clean.isdigit() else 0

            if product_id == 0:
                return None

            if branch_id:
                cursor.execute("""
                    SELECT p.id, p.name, p.price, p.stock, c.name as category, p.barcode_url, p.image_url
                    FROM products p
                    LEFT JOIN categories c ON p.category_id = c.id
                    WHERE p.id = %s AND p.branch_id = %s
                """, (product_id, branch_id))
            else:
                cursor.execute("""
                    SELECT p.id, p.name, p.price, p.stock, c.name as category, p.barcode_url, p.image_url
                    FROM products p
                    LEFT JOIN categories c ON p.category_id = c.id
                    WHERE p.id = %s
                """, (product_id,))

            result = cursor.fetchone()
            if result:
                return {
                    "id": result[0], "name": result[1], "price": result[2],
                    "stock": result[3], "category": result[4],
                    "barcode_url": result[5], "image_url": result[6]
                }
            return None
        except Exception as e:
            print(f"Error getting product by barcode: {e}")
            return None
        finally:
            cursor.close()
            conn.close()
    return None


def regenerate_product_barcode(product_id, product_name):
    """Regenerate barcode for an existing product."""
    barcode_path = generate_barcode(product_id, product_name)
    if barcode_path:
        return update_product_barcode(product_id, barcode_path)
    return False


# ─── Products ────────────────────────────────────────────────────────────────

def fetch_products(branch_id=None, category=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor(dictionary=True)
            conditions = []
            params = []

            if branch_id is not None:
                conditions.append("p.branch_id = %s")
                params.append(branch_id)

            if category and category != "All":
                if isinstance(category, dict):
                    category = category.get("name")
                conditions.append("c.name = %s")
                params.append(category)

            where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""

            query = f"""
                SELECT p.id, p.name, p.price, p.stock, p.cost_price, c.name AS category, p.branch_id
                FROM products p
                LEFT JOIN categories c ON p.category_id = c.id
                {where_clause}
            """
            cursor.execute(query, tuple(params))
            products = cursor.fetchall()
            return products
        except Error as e:
            print(f"Error fetching products: {e}")
            return []
        finally:
            conn.close()
    return []


def add_product(name, price, cost_price, stock, category_name, image_path=None, branch_id=None):
    """Add product with automatic barcode generation. Returns product_id (int)."""
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()

            # Get or create category (scoped to branch if provided)
            if branch_id:
                cursor.execute("SELECT id FROM categories WHERE name = %s AND branch_id = %s", (category_name, branch_id))
            else:
                cursor.execute("SELECT id FROM categories WHERE name = %s", (category_name,))
            category = cursor.fetchone()
            if category:
                category_id = category[0]
            else:
                cursor.execute(
                    "INSERT INTO categories (name, branch_id) VALUES (%s, %s)",
                    (category_name, branch_id)
                )
                conn.commit()
                category_id = cursor.lastrowid

            # Insert product
            cursor.execute("""
                INSERT INTO products (name, price, cost_price, stock, category_id, image_url, branch_id)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, (name, price, cost_price, stock, category_id, image_path or '', branch_id))
            conn.commit()
            product_id = cursor.lastrowid

            # Generate and store barcode
            barcode_path = generate_barcode(product_id, name)
            if barcode_path:
                cursor.execute("UPDATE products SET barcode_url = %s WHERE id = %s", (barcode_path, product_id))
                conn.commit()

            return product_id

        except Error as e:
            print(f"Error adding product: {e}")
            return None
        finally:
            try:
                cursor.fetchall()
            except Exception:
                pass
            cursor.close()
            conn.close()
    return None


def update_name(product_id, new_name, branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            branch_filter = f" AND branch_id = {branch_id}" if branch_id else ""
            cursor.execute(
                f"UPDATE products SET name = %s WHERE id = %s{branch_filter}",
                (new_name, product_id)
            )
            conn.commit()
        except Error as e:
            print(f"Error updating name: {e}")
        finally:
            conn.close()


def update_stock(product_id, new_stock, branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            branch_filter = f" AND branch_id = {branch_id}" if branch_id else ""
            cursor.execute(
                f"UPDATE products SET stock = %s WHERE id = %s{branch_filter}",
                (new_stock, product_id)
            )
            conn.commit()
        except Error as e:
            print(f"Error updating stock: {e}")
        finally:
            conn.close()


def update_price(product_id, new_price, branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            branch_filter = f" AND branch_id = {branch_id}" if branch_id else ""
            cursor.execute(
                f"UPDATE products SET price = %s WHERE id = %s{branch_filter}",
                (new_price, product_id)
            )
            conn.commit()
        except Error as e:
            print(f"Error updating price: {e}")
        finally:
            conn.close()


def update_cost_price(product_id, new_cost_price, branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            branch_filter = f" AND branch_id = {branch_id}" if branch_id else ""
            cursor.execute(
                f"UPDATE products SET cost_price = %s WHERE id = %s{branch_filter}",
                (new_cost_price, product_id)
            )
            conn.commit()
        except Error as e:
            print(f"Error updating cost price: {e}")
        finally:
            conn.close()


def update_category(product_id, new_category_id, branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            branch_filter = f" AND branch_id = {branch_id}" if branch_id else ""
            cursor.execute(
                f"UPDATE products SET category_id = %s WHERE id = %s{branch_filter}",
                (new_category_id, product_id)
            )
            conn.commit()
        except Error as e:
            print(f"Error updating category: {e}")
        finally:
            conn.close()


def update_image(product_id, image_url, branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            branch_filter = f" AND branch_id = {branch_id}" if branch_id else ""
            cursor.execute(
                f"UPDATE products SET image_url = %s WHERE id = %s{branch_filter}",
                (image_url, product_id)
            )
            conn.commit()
        except Error as e:
            print(f"Error updating image: {e}")
        finally:
            conn.close()


def fetch_product_by_id(product_id, branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor(dictionary=True)
            branch_filter = f" AND branch_id = {branch_id}" if branch_id else ""
            cursor.execute(f"SELECT * FROM products WHERE id = %s{branch_filter}", (product_id,))
            product = cursor.fetchone()
            return product
        except Error as e:
            print(f"Error fetching product by ID: {e}")
            return None
        finally:
            conn.close()
    return None


def delete_product_from_db(product_id, branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            branch_filter = f" AND branch_id = {branch_id}" if branch_id else ""
            cursor.execute(f"DELETE FROM products WHERE id = %s{branch_filter}", (product_id,))
            conn.commit()
        except Error as e:
            print(f"Error deleting product: {e}")
        finally:
            conn.close()


# ─── Categories ──────────────────────────────────────────────────────────────

def add_category(category_name, branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            cursor.execute("INSERT INTO categories (name, branch_id) VALUES (%s, %s)", (category_name, branch_id))
            conn.commit()
        except Error as e:
            print(f"Error adding category: {e}")
        finally:
            conn.close()


def fetch_categories_from_db(branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor(dictionary=True)
            branch_filter = f" WHERE branch_id = {branch_id}" if branch_id else ""
            cursor.execute(f"SELECT id, name FROM categories{branch_filter}")
            categories = cursor.fetchall()
            return categories
        except Error as e:
            print(f"Error fetching categories: {e}")
            return []
        finally:
            conn.close()
    return []


def delete_category(category_id, branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            if branch_id:
                cursor.execute("DELETE FROM categories WHERE id = %s AND branch_id = %s", (category_id, branch_id))
            else:
                cursor.execute("DELETE FROM categories WHERE id = %s", (category_id,))
            conn.commit()
        except Error as e:
            print(f"Error deleting category: {e}")
        finally:
            conn.close()


# ─── Employees ───────────────────────────────────────────────────────────────

def fetch_employees(branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor(dictionary=True)
            if branch_id:
                cursor.execute("SELECT * FROM employees WHERE branch_id = %s", (branch_id,))
            else:
                cursor.execute("SELECT * FROM employees")
            return cursor.fetchall()
        except Error as e:
            st.error(f"Error fetching employees: {e}")
            return []
        finally:
            conn.close()
    return []


def add_new_employee(name, phone, branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM employees ORDER BY id ASC")
            existing_ids = [row[0] for row in cursor.fetchall()]
            next_id = 1
            for eid in existing_ids:
                if eid == next_id:
                    next_id += 1
                else:
                    break
            cursor.execute(
                "INSERT INTO employees (id, name, whatsapp_number, branch_id) VALUES (%s, %s, %s, %s)",
                (next_id, name, phone, branch_id)
            )
            conn.commit()
        except Exception as e:
            st.error(f"Error adding employee: {e}")
        finally:
            conn.close()


def delete_employee(employee_id, branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            if branch_id:
                cursor.execute("DELETE FROM employees WHERE id = %s AND branch_id = %s", (employee_id, branch_id))
            else:
                cursor.execute("DELETE FROM employees WHERE id = %s", (employee_id,))
            conn.commit()
            st.success(f"Employee with ID {employee_id} deleted successfully.")
        except Error as e:
            st.error(f"Error deleting employee: {e}")
        finally:
            conn.close()


def update_employee(employee_id, new_name, new_phone, branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            branch_filter = f" AND branch_id = {branch_id}" if branch_id else ""
            cursor.execute(
                f"UPDATE employees SET name = %s, whatsapp_number = %s WHERE id = %s{branch_filter}",
                (new_name, new_phone, employee_id)
            )
            conn.commit()
        except Error as e:
            print(f"Error updating employee: {e}")
        finally:
            conn.close()


def clear_all_employees(branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            branch_filter = f" WHERE branch_id = {branch_id}" if branch_id else ""
            cursor.execute(f"DELETE FROM employees{branch_filter}")
            conn.commit()
        except Error as e:
            print(f"Error clearing employees: {e}")
        finally:
            conn.close()


def create_attendance_table():
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS attendance (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    employee_id INT,
                    status VARCHAR(255),
                    date DATE,
                    FOREIGN KEY (employee_id) REFERENCES employees(id)
                );
            ''')
            conn.commit()
        except Error as e:
            print(f"Error creating attendance table: {e}")
        finally:
            conn.close()


# ─── Vendors ─────────────────────────────────────────────────────────────────

def fetch_vendors(branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor(dictionary=True)
            branch_filter = f" WHERE branch_id = {branch_id}" if branch_id else ""
            cursor.execute(f"SELECT * FROM vendors{branch_filter}")
            return cursor.fetchall()
        except Error as e:
            print(f"Error fetching vendors: {e}")
            return []
        finally:
            conn.close()
    return []


def add_vendor(name, phone, service_products, branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO vendors (name, phone, service_products, branch_id) VALUES (%s, %s, %s, %s)",
                (name, phone, service_products, branch_id)
            )
            conn.commit()
        except Error as e:
            print(f"Error adding vendor: {e}")
        finally:
            conn.close()


def delete_vendor(vendor_id, branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            branch_filter = f" AND branch_id = {branch_id}" if branch_id else ""
            cursor.execute(f"DELETE FROM vendors WHERE id = %s{branch_filter}", (vendor_id,))
            conn.commit()
        except Error as e:
            print(f"Error deleting vendor: {e}")
        finally:
            conn.close()


# ─── Sales ───────────────────────────────────────────────────────────────────

def fetch_sales_records(branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor(dictionary=True)
            branch_filter = f" AND s.branch_id = {branch_id}" if branch_id else ""
            query = f"""
                SELECT
                    s.id AS sale_id,
                    s.total_price,
                    s.sale_date,
                    s.source,
                    c.customer_name AS customer_name,
                    GROUP_CONCAT(CONCAT(p.name, ' (x', si.quantity, ')') SEPARATOR ', ') AS products
                FROM sales s
                LEFT JOIN customers c ON s.customer_id = c.id
                LEFT JOIN sale_items si ON s.id = si.sale_id
                LEFT JOIN products p ON si.product_id = p.id
                WHERE 1=1 {branch_filter}
                GROUP BY s.id
                ORDER BY s.sale_date DESC
            """
            cursor.execute(query)
            return cursor.fetchall()
        except Exception as e:
            print(f"Error fetching sales records: {e}")
            return []
        finally:
            conn.close()
    return []


def fetch_purchase_records(branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor(dictionary=True)
            branch_filter = f" AND p.branch_id = {branch_id}" if branch_id else ""
            cursor.execute(f"""
                SELECT p.id, p.product_id, p.vendor_id, p.quantity, p.purchase_date,
                       (p.quantity * pr.cost_price) AS total_amount, pr.name AS product_name
                FROM purchases p
                JOIN products pr ON p.product_id = pr.id
                WHERE 1=1 {branch_filter}
            """)
            return cursor.fetchall()
        except Error as e:
            print(f"Error fetching purchase records: {e}")
            return []
        finally:
            conn.close()
    return []


def create_sales_table():
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS sales (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    product_id INT,
                    quantity INT,
                    total_price DECIMAL(10,2),
                    sale_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    branch_id INT,
                    FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
                )
            """)
            conn.commit()
        except Error as e:
            print(f"Error creating sales table: {e}")
        finally:
            conn.close()

from mysql.connector import errors

def record_pos_sale(cart, customer_id, paid_amount, branch_id=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        total_price = sum(item["quantity"] * item["sale_price"] for item in cart)
        due_amount = 0
        payment_due_date = None

        cursor.execute("""
            INSERT INTO sales (customer_id, total_price, paid_amount, due_amount, credit_sale, payment_due_date, sale_date, source, branch_id)
            VALUES (%s, %s, %s, %s, FALSE, %s, NOW(), 'POS', %s)
        """, (customer_id, total_price, paid_amount, due_amount, payment_due_date, branch_id))

        sale_id = cursor.lastrowid

        for item in cart:
            sale_price = item.get("sale_price", Decimal("0.00"))
            cursor.execute("""
                INSERT INTO sale_items (sale_id, product_id, quantity, sale_price)
                VALUES (%s, %s, %s, %s)
            """, (sale_id, item["product_id"], item["quantity"], sale_price))

            if branch_id:
                cursor.execute("""
                    UPDATE products SET stock = stock - %s WHERE id = %s AND branch_id = %s
                """, (item["quantity"], item["product_id"], branch_id))
            else:
                cursor.execute("""
                    UPDATE products SET stock = stock - %s WHERE id = %s
                """, (item["quantity"], item["product_id"]))

        conn.commit()
        return True
    except Exception as e:
        st.error(f"Error: {e}")
        conn.rollback()
        return False
    finally:
        conn.close()


def execute_query(query, values=()):
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(query, values)
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"Database Error: {e}")


# ─── Payroll / Employees ─────────────────────────────────────────────────────

def initialize_tables():
    conn = get_db_connection()
    if not conn:
        return
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS employees (
            id INT AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(255) NOT NULL,
            whatsapp_number VARCHAR(20),
            branch_id INT
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS payroll (
            id INT AUTO_INCREMENT PRIMARY KEY,
            employee_id INT,
            month VARCHAR(20),
            year INT,
            salary DECIMAL(10,2),
            is_paid BOOLEAN DEFAULT 0,
            UNIQUE(employee_id, month, year),
            FOREIGN KEY (employee_id) REFERENCES employees(id)
        )
    ''')
    conn.commit()
    conn.close()

def mark_as_paid(employee_id, month, year, salary, payment_date, branch_id=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        """INSERT INTO payroll (employee_id, month, year, salary, is_paid, payment_date)
           VALUES (%s, %s, %s, %s, 1, %s)
           ON DUPLICATE KEY UPDATE is_paid=1, payment_date=%s""",
        (employee_id, month, year, salary, payment_date, payment_date)
    )
    conn.commit()
    conn.close()


def fetch_payroll(month, year, branch_id=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    if branch_id:
        cursor.execute("""
            SELECT e.name, p.salary, p.is_paid, p.payment_date
            FROM payroll p
            JOIN employees e ON p.employee_id = e.id
            WHERE p.month = %s AND p.year = %s AND e.branch_id = %s
        """, (month, year, branch_id))
    else:
        cursor.execute("""
            SELECT e.name, p.salary, p.is_paid, p.payment_date
            FROM payroll p
            JOIN employees e ON p.employee_id = e.id
            WHERE p.month = %s AND p.year = %s
        """, (month, year))
    data = cursor.fetchall()
    conn.close()
    return data


def fetch_paid_employee_ids(month, year, branch_id=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    if branch_id:
        cursor.execute("""
            SELECT DISTINCT p.employee_id
            FROM payroll p
            JOIN employees e ON p.employee_id = e.id
            WHERE p.month = %s AND p.year = %s AND p.is_paid = 1 AND e.branch_id = %s
        """, (month, year, branch_id))
    else:
        cursor.execute("""
            SELECT DISTINCT employee_id FROM payroll
            WHERE month = %s AND year = %s AND is_paid = 1
        """, (month, year))
    paid_employees = cursor.fetchall()
    conn.close()
    return {emp[0] for emp in paid_employees}


def fetch_monthly_payroll_for_ledger(month, year, branch_id=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    branch_filter = f" AND branch_id = {branch_id}" if branch_id else ""
    cursor.execute(f"""
        SELECT payment_date, SUM(salary) as total_salary
        FROM payroll
        WHERE month = %s AND year = %s AND is_paid = 1{branch_filter}
        GROUP BY payment_date
        ORDER BY payment_date
    """, (month, year))
    payroll_data = cursor.fetchall()
    conn.close()
    return payroll_data


def fetch_paid_employees_details(month, year, branch_id=None):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    if branch_id:
        cursor.execute("""
            SELECT e.id, e.name, e.whatsapp_number, p.salary, p.payment_date
            FROM payroll p
            JOIN employees e ON p.employee_id = e.id
            WHERE p.month = %s AND p.year = %s AND p.is_paid = 1 AND e.branch_id = %s
            ORDER BY e.name
        """, (month, year, branch_id))
    else:
        cursor.execute("""
            SELECT e.id, e.name, e.whatsapp_number, p.salary, p.payment_date
            FROM payroll p
            JOIN employees e ON p.employee_id = e.id
            WHERE p.month = %s AND p.year = %s AND p.is_paid = 1
            ORDER BY e.name
        """, (month, year))
    employees = cursor.fetchall()
    conn.close()
    return employees


# ─── Sales module helpers ─────────────────────────────────────────────────────

def update_stock_after_sale(product_id, quantity_sold, branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            branch_filter = f" AND branch_id = {branch_id}" if branch_id else ""
            cursor.execute(
                f"UPDATE products SET stock = stock - %s WHERE id = %s{branch_filter}",
                (quantity_sold, product_id)
            )
            conn.commit()
        except Error as e:
            print(f"Error updating stock after sale: {e}")
        finally:
            conn.close()


def fetch_expense_records(branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor(dictionary=True)
            branch_filter = f" WHERE branch_id = {branch_id}" if branch_id else ""
            cursor.execute(f"SELECT * FROM expenses{branch_filter}")
            return cursor.fetchall()
        except Error as e:
            print(f"Error fetching expense records: {e}")
            return []
        finally:
            conn.close()
    return []


# ─── Customers ───────────────────────────────────────────────────────────────

def fetch_customers_from_sales(branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor(dictionary=True)
            if branch_id:
                query = """
                    SELECT DISTINCT c.customer_name, c.id
                    FROM sales s
                    JOIN customers c ON s.customer_id = c.id
                    WHERE s.customer_id IS NOT NULL AND s.branch_id = %s AND c.branch_id = %s
                    ORDER BY c.customer_name
                """
                cursor.execute(query, (branch_id, branch_id))
            else:
                query = """
                    SELECT DISTINCT c.customer_name
                    FROM sales s
                    JOIN customers c ON s.customer_id = c.id
                    WHERE s.customer_id IS NOT NULL
                    ORDER BY c.customer_name
                """
                cursor.execute(query)
            return cursor.fetchall()
        except Error as e:
            print(f"Error fetching customers: {e}")
            return []
        finally:
            conn.close()
    return []


def delete_customer_from_sales(customer_id, branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            if branch_id:
                cursor.execute("UPDATE sales SET customer_id = NULL WHERE customer_id = %s AND branch_id = %s", (customer_id, branch_id))
                cursor.execute("DELETE FROM customers WHERE id = %s AND branch_id = %s", (customer_id, branch_id))
            else:
                cursor.execute("UPDATE sales SET customer_id = NULL WHERE customer_id = %s", (customer_id,))
                cursor.execute("DELETE FROM customers WHERE id = %s", (customer_id,))
            conn.commit()
        except Error as e:
            print(f"Error deleting customer: {e}")
        finally:
            conn.close()


def get_or_create_customer(customer_name, branch_id=None):
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        try:
            if branch_id:
                cursor.execute("SELECT id FROM customers WHERE customer_name = %s AND branch_id = %s", (customer_name, branch_id))
            else:
                cursor.execute("SELECT id FROM customers WHERE customer_name = %s", (customer_name,))
            result = cursor.fetchone()
            if result:
                return result[0]
            if branch_id:
                cursor.execute("INSERT INTO customers (customer_name, customer_number, branch_id) VALUES (%s, %s, %s)", (customer_name, "N/A", branch_id))
            else:
                cursor.execute("INSERT INTO customers (customer_name) VALUES (%s)", (customer_name,))
            conn.commit()
            return cursor.lastrowid
        except Exception as e:
            st.error(f"Error getting or creating customer: {e}")
            conn.rollback()
            return None
        finally:
            cursor.close()
            conn.close()
    return None


def add_customer(customer_name, customer_number, branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            if branch_id:
                cursor.execute(
                    "INSERT INTO customers (customer_name, customer_number, branch_id) VALUES (%s, %s, %s)",
                    (customer_name, customer_number, branch_id)
                )
            else:
                cursor.execute(
                    "INSERT INTO customers (customer_name, customer_number) VALUES (%s, %s)",
                    (customer_name, customer_number)
                )
            conn.commit()
        except Error as e:
            print(f"Error adding customer: {e}")
        finally:
            conn.close()


def update_customer(customer_id, customer_name, customer_number, branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            if branch_id:
                cursor.execute(
                    "UPDATE customers SET customer_name = %s, customer_number = %s WHERE id = %s AND branch_id = %s",
                    (customer_name, customer_number, customer_id, branch_id)
                )
            else:
                cursor.execute(
                    "UPDATE customers SET customer_name = %s, customer_number = %s WHERE id = %s",
                    (customer_name, customer_number, customer_id)
                )
            conn.commit()
        except Error as e:
            print(f"Error updating customer: {e}")
        finally:
            conn.close()


def fetch_customers(branch_id=None):
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            if branch_id:
                cursor.execute("SELECT id, customer_name, customer_number FROM customers WHERE branch_id = %s ORDER BY customer_name", (branch_id,))
            else:
                cursor.execute("SELECT id, customer_name, customer_number FROM customers ORDER BY customer_name")
            return cursor.fetchall()
        except Exception as e:
            st.error(f"Error fetching customers: {e}")
            return []
        finally:
            conn.close()
    return []


def upload_bulk_customers(file, branch_id=None):
    try:
        df = pd.read_excel(file, engine='openpyxl')
        if 'Customer Name' not in df.columns or 'Customer Number' not in df.columns:
            st.error("Excel file must contain 'Customer Name' and 'Customer Number' columns.")
            return
        conn = get_db_connection()
        cursor = conn.cursor()
        for _, row in df.iterrows():
            customer_name = row['Customer Name']
            customer_number = row['Customer Number']
            cursor.execute(
                "INSERT INTO customers (customer_name, customer_number, branch_id) VALUES (%s, %s, %s)",
                (customer_name, customer_number, branch_id)
            )
        conn.commit()
        conn.close()
        st.success(f"Successfully uploaded {len(df)} customers.")
    except Exception as e:
        st.error(f"Error uploading customers: {e}")


def export_customers_to_excel(branch_id=None):
    try:
        customers = fetch_customers(branch_id)
        if customers:
            customers_df = pd.DataFrame(customers, columns=["ID", "Customer Name", "Customer Number"])
            excel_file = BytesIO()
            with pd.ExcelWriter(excel_file, engine='xlsxwriter') as writer:
                customers_df.to_excel(writer, index=False, sheet_name="Customers")
            excel_file.seek(0)
            st.download_button(
                label="Download Customer Data as Excel",
                data=excel_file,
                file_name="customers.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
        else:
            st.write("No customer data found to export.")
    except Exception as e:
        st.error(f"Error exporting customer data: {e}")


# ─── Returns ─────────────────────────────────────────────────────────────────

def fetch_sale_details(sale_id, branch_id=None):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    query = """
        SELECT p.name AS product_name, si.quantity, si.sale_price AS price
        FROM sale_items si
        JOIN products p ON si.product_id = p.id
        JOIN sales s ON si.sale_id = s.id
        WHERE si.sale_id = %s
    """
    params = [sale_id]
    if branch_id:
        query += " AND s.branch_id = %s"
        params.append(branch_id)
    cursor.execute(query, params)
    result = cursor.fetchall()
    conn.close()
    return result


def update_product_stock_after_return(product_name, return_qty, branch_id=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    branch_filter = f" AND branch_id = {branch_id}" if branch_id else ""
    cursor.execute(f"UPDATE products SET stock = stock + %s WHERE name = %s{branch_filter}", (return_qty, product_name))
    conn.commit()
    conn.close()


def update_sale_after_return(sale_id, return_amount, branch_id=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    branch_filter = f" AND branch_id = {branch_id}" if branch_id else ""
    cursor.execute(f"SELECT total_price FROM sales WHERE id = %s{branch_filter}", (sale_id,))
    result = cursor.fetchone()
    if result:
        new_total = max(0, result[0] - return_amount)
        cursor.execute(f"UPDATE sales SET total_price = %s WHERE id = %s{branch_filter}", (new_total, sale_id))
        conn.commit()
    conn.close()


def add_returned_product_to_returns_table(sale_id, product_name, qty, return_amount, return_date, customer_name, reason, branch_id=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO returns (sale_id, product_name, quantity, return_amount, return_date, customer_name, reason, branch_id)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
    """, (sale_id, product_name, qty, return_amount, return_date, customer_name, reason, branch_id))
    conn.commit()
    conn.close()


def fetch_returns_from_returns_table(branch_id=None):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    branch_filter = f" WHERE branch_id = {branch_id}" if branch_id else ""
    cursor.execute(f"SELECT * FROM returns{branch_filter} ORDER BY return_date DESC")
    result = cursor.fetchall()
    conn.close()
    return result


# ─── Ledger helpers ───────────────────────────────────────────────────────────

def get_total_sales_by_date(date_str, branch_id=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    branch_filter = f" AND branch_id = {branch_id}" if branch_id else ""
    cursor.execute(f"SELECT COALESCE(SUM(total_price), 0) FROM sales WHERE DATE(sale_date) = %s{branch_filter}", (date_str,))
    result = cursor.fetchone()[0]
    conn.close()
    return result


def get_total_purchases_by_date(date_str, branch_id=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    branch_filter = f" AND branch_id = {branch_id}" if branch_id else ""
    cursor.execute(f"SELECT COALESCE(SUM(total_amount), 0) FROM purchases WHERE DATE(purchase_date) = %s{branch_filter}", (date_str,))
    result = cursor.fetchone()[0]
    conn.close()
    return result


def get_total_expenses_by_date(date_str, branch_id=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    branch_filter = f" AND branch_id = {branch_id}" if branch_id else ""
    cursor.execute(f"SELECT COALESCE(SUM(amount), 0) FROM expenses WHERE DATE(expense_date) = %s{branch_filter}", (date_str,))
    result = cursor.fetchone()[0]
    conn.close()
    return result


# ─── Module list (shared across auth + trial) ────────────────────────────────

def get_available_modules():
    return [
        "POS System",
        "Inventory Management",
        "Attendance Management",
        "Shopify",
        "WhatsApp",
        "Dashboard",
        "Purchase",
        "Payroll",
        "Sales",
        "Credit Sales",
    ]


# ─── All table creation functions ────────────────────────────────────────────

def _create_branches(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS branches (
            id INT AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(100) NOT NULL,
            location VARCHAR(255)
        )
    """)


def _create_users(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INT AUTO_INCREMENT PRIMARY KEY,
            username VARCHAR(50) UNIQUE NOT NULL,
            password_hash VARCHAR(128) NOT NULL,
            full_name VARCHAR(100) NOT NULL,
            email VARCHAR(100),
            role VARCHAR(20) NOT NULL,
            branch_id INT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_login TIMESTAMP NULL,
            FOREIGN KEY (branch_id) REFERENCES branches(id) ON DELETE SET NULL
        )
    """)


def _create_user_permissions(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_permissions (
            permission_id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            module_name VARCHAR(50) NOT NULL,
            has_access BOOLEAN DEFAULT FALSE,
            FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
            UNIQUE KEY unique_user_module (user_id, module_name)
        )
    """)


def _create_user_sessions(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_sessions (
            token VARCHAR(128) PRIMARY KEY,
            session_data TEXT NOT NULL,
            browser_id VARCHAR(128) NOT NULL,
            expires FLOAT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)


def _create_activity_logs(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS activity_logs (
            log_id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT,
            activity_description TEXT NOT NULL,
            ip_address VARCHAR(45),
            branch_id INT,
            activity_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE SET NULL
        )
    """)


def _create_categories(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS categories (
            id INT AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(100) NOT NULL,
            branch_id INT
        )
    """)


def _create_products(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INT AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(255) NOT NULL,
            price DECIMAL(10,2) NOT NULL DEFAULT 0,
            cost_price DECIMAL(10,2) NOT NULL DEFAULT 0,
            stock INT NOT NULL DEFAULT 0,
            category_id INT,
            image_url VARCHAR(500),
            barcode_url VARCHAR(500),
            branch_id INT,
            FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE SET NULL
        )
    """)


def _create_employees(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS employees (
            id INT AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(255) NOT NULL,
            whatsapp_number VARCHAR(20),
            branch_id INT
        )
    """)


def _create_payroll(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS payroll (
            id INT AUTO_INCREMENT PRIMARY KEY,
            employee_id INT,
            month VARCHAR(20),
            year INT,
            salary DECIMAL(10,2),
            is_paid BOOLEAN DEFAULT 0,
            payment_date DATE,
            UNIQUE(employee_id, month, year),
            FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE CASCADE
        )
    """)


def _create_attendance(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS attendance (
            id INT AUTO_INCREMENT PRIMARY KEY,
            employee_id INT,
            status VARCHAR(255),
            date DATE,
            FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE CASCADE
        )
    """)


def _create_vendors(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS vendors (
            id INT AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(255) NOT NULL,
            phone VARCHAR(20),
            service_products TEXT,
            branch_id INT
        )
    """)


def _create_customers(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS customers (
            id INT AUTO_INCREMENT PRIMARY KEY,
            customer_name VARCHAR(255) NOT NULL,
            customer_number VARCHAR(50),
            branch_id INT
        )
    """)


def _create_sales(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sales (
            id INT AUTO_INCREMENT PRIMARY KEY,
            customer_id INT,
            total_price DECIMAL(10,2) DEFAULT 0,
            paid_amount DECIMAL(10,2) DEFAULT 0,
            due_amount DECIMAL(10,2) DEFAULT 0,
            credit_sale BOOLEAN DEFAULT FALSE,
            payment_due_date DATE,
            sale_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            source VARCHAR(50) DEFAULT 'POS',
            branch_id INT,
            FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE SET NULL
        )
    """)


def _create_sale_items(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sale_items (
            id INT AUTO_INCREMENT PRIMARY KEY,
            sale_id INT NOT NULL,
            product_id INT,
            quantity INT NOT NULL DEFAULT 1,
            sale_price DECIMAL(10,2) DEFAULT 0,
            FOREIGN KEY (sale_id) REFERENCES sales(id) ON DELETE CASCADE,
            FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE SET NULL
        )
    """)


def _create_purchase_orders(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS purchase_orders (
            id INT AUTO_INCREMENT PRIMARY KEY,
            vendor_id INT,
            total_amount DECIMAL(10,2) DEFAULT 0,
            order_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (vendor_id) REFERENCES vendors(id) ON DELETE SET NULL
        )
    """)


def _create_purchases(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS purchases (
            id INT AUTO_INCREMENT PRIMARY KEY,
            product_id INT,
            vendor_id INT,
            quantity INT DEFAULT 0,
            order_id INT,
            cost_price DECIMAL(10,2) DEFAULT 0,
            total_amount DECIMAL(10,2) DEFAULT 0,
            purchase_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            branch_id INT,
            FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE SET NULL,
            FOREIGN KEY (vendor_id) REFERENCES vendors(id) ON DELETE SET NULL,
            FOREIGN KEY (order_id) REFERENCES purchase_orders(id) ON DELETE SET NULL
        )
    """)


def _create_expenses(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS expenses (
            id INT AUTO_INCREMENT PRIMARY KEY,
            amount DECIMAL(10,2) NOT NULL,
            person_name VARCHAR(255),
            description TEXT,
            expense_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            branch_id INT
        )
    """)


def _create_returns(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS returns (
            id INT AUTO_INCREMENT PRIMARY KEY,
            sale_id INT,
            product_name VARCHAR(255),
            quantity INT DEFAULT 1,
            return_amount DECIMAL(10,2) DEFAULT 0,
            return_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            customer_name VARCHAR(255),
            reason TEXT,
            branch_id INT,
            FOREIGN KEY (sale_id) REFERENCES sales(id) ON DELETE SET NULL
        )
    """)


def _create_trial_tables_inner(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS trials (
            trial_id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            start_date DATETIME NOT NULL,
            end_date DATETIME NOT NULL,
            is_active BOOLEAN DEFAULT TRUE,
            FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS email_verification (
            email VARCHAR(100) PRIMARY KEY,
            otp VARCHAR(6) NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            expires_at TIMESTAMP NOT NULL
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_databases (
            user_id INT PRIMARY KEY,
            db_name VARCHAR(255) NOT NULL,
            expiration_date DATETIME NOT NULL
        )
    """)


def _seed_admin(cursor, conn):
    import hashlib
    cursor.execute("SELECT COUNT(*) FROM users WHERE username = 'admin'")
    if cursor.fetchone()[0] == 0:
        cursor.execute("SELECT id FROM branches WHERE name = 'admin'")
        row = cursor.fetchone()
        if not row:
            cursor.execute("INSERT INTO branches (name, location) VALUES ('admin', 'Created by system')")
            conn.commit()
            admin_branch_id = cursor.lastrowid
        else:
            admin_branch_id = row[0]

        admin_hash = hashlib.sha256("admin123".encode()).hexdigest()
        cursor.execute("""
            INSERT INTO users (username, password_hash, full_name, email, role, branch_id)
            VALUES ('admin', %s, 'Administrator', 'admin@example.com', 'admin', %s)
        """, (admin_hash, admin_branch_id))
        conn.commit()
        admin_id = cursor.lastrowid

        for module in get_available_modules():
            cursor.execute("""
                INSERT INTO user_permissions (user_id, module_name, has_access)
                VALUES (%s, %s, TRUE)
            """, (admin_id, module))
        conn.commit()
        print("  Default admin user created (username: admin, password: admin123)")


def create_users_table():
    """Create users/permissions/sessions tables and seed default admin."""
    conn = get_initial_db_connection()
    if not conn:
        return
    cursor = conn.cursor()
    try:
        _create_users(cursor)
        _create_user_permissions(cursor)
        _create_user_sessions(cursor)
        conn.commit()
        _seed_admin(cursor, conn)
    except Error as e:
        print(f"Error in create_users_table: {e}")
    finally:
        cursor.close()
        conn.close()


def create_trial_tables():
    """Create trial-related tables in streamlit_branch."""
    conn = get_initial_db_connection()
    if not conn:
        return False
    cursor = conn.cursor()
    try:
        _create_trial_tables_inner(cursor)
        conn.commit()
        return True
    except Error as e:
        print(f"Error creating trial tables: {e}")
        return False
    finally:
        cursor.close()
        conn.close()


def initialize_database():
    """Create all tables in correct dependency order, then seed admin user."""
    conn = get_initial_db_connection()
    if not conn:
        print("Cannot connect to database. Is MySQL running?")
        return False
    cursor = conn.cursor()
    try:
        steps = [
            ("branches",         _create_branches),
            ("users",            _create_users),
            ("user_permissions", _create_user_permissions),
            ("user_sessions",    _create_user_sessions),
            ("activity_logs",    _create_activity_logs),
            ("categories",       _create_categories),
            ("products",         _create_products),
            ("employees",        _create_employees),
            ("payroll",          _create_payroll),
            ("attendance",       _create_attendance),
            ("vendors",          _create_vendors),
            ("customers",        _create_customers),
            ("sales",            _create_sales),
            ("sale_items",       _create_sale_items),
            ("purchase_orders",  _create_purchase_orders),
            ("purchases",        _create_purchases),
            ("expenses",         _create_expenses),
            ("returns",          _create_returns),
            ("trial tables",     _create_trial_tables_inner),
        ]
        for name, fn in steps:
            try:
                fn(cursor)
                conn.commit()
                print(f"  OK   {name}")
            except Error as e:
                print(f"  FAIL {name}: {e}")

        _seed_admin(cursor, conn)
        print("\nDatabase initialization complete.")
        return True
    except Error as e:
        print(f"Fatal error: {e}")
        return False
    finally:
        cursor.close()
        conn.close()


if __name__ == "__main__":
    initialize_database()
