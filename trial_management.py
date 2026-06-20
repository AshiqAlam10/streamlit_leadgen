import traceback
import mysql.connector
import streamlit as st
import hashlib
import smtplib
import random
import string
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime, timedelta
from database import get_initial_db_connection, DB_HOST, DB_USERNAME, DB_PASSWORD, DB_NAME
from database import create_trial_tables, get_available_modules
from mysql.connector import Error
import os
import json

def _get_modules():
    return get_available_modules()

EMAIL_HOST = "smtp.gmail.com"
EMAIL_PORT = 587
EMAIL_USER = "trivsysprivateltd@gmail.com"
EMAIL_PASSWORD = "wmmg wnko yfxb uiwh"

TRIAL_PERIOD_DAYS = 3

OTP_DIR = "otp_storage"
os.makedirs(OTP_DIR, exist_ok=True)


def is_email_registered(email):
    conn = get_initial_db_connection()
    if conn:
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT COUNT(*) FROM users WHERE email = %s", (email,))
            return cursor.fetchone()[0] > 0
        except Error as e:
            print(f"Error checking email: {e}")
            return False
        finally:
            cursor.close()
            conn.close()
    return False


def is_username_registered(username):
    conn = get_initial_db_connection()
    if conn:
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT COUNT(*) FROM users WHERE username = %s", (username,))
            return cursor.fetchone()[0] > 0
        except Error as e:
            print(f"Error checking username: {e}")
            return False
        finally:
            cursor.close()
            conn.close()
    return False


def generate_otp():
    return ''.join(random.choices(string.digits, k=6))


def save_otp(email, otp):
    conn = get_initial_db_connection()
    if conn:
        cursor = conn.cursor()
        try:
            expires_at = (datetime.now() + timedelta(minutes=10)).strftime('%Y-%m-%d %H:%M:%S')
            cursor.execute("DELETE FROM email_verification WHERE email = %s", (email,))
            cursor.execute("""
                INSERT INTO email_verification (email, otp, expires_at)
                VALUES (%s, %s, %s)
            """, (email, otp, expires_at))
            conn.commit()
            return True
        except Error as e:
            print(f"Error saving OTP: {e}")
            return False
        finally:
            cursor.close()
            conn.close()
    return False


def verify_otp(email, otp):
    conn = get_initial_db_connection()
    if conn:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                SELECT * FROM email_verification
                WHERE email = %s AND otp = %s AND expires_at > NOW()
            """, (email, otp))
            result = cursor.fetchone()
            if result:
                cursor.execute("DELETE FROM email_verification WHERE email = %s", (email,))
                conn.commit()
                return True
            return False
        except Error as e:
            print(f"Error verifying OTP: {e}")
            return False
        finally:
            cursor.close()
            conn.close()
    return False


def send_otp_email(email, otp):
    try:
        msg = MIMEMultipart()
        msg['From'] = EMAIL_USER
        msg['To'] = email
        msg['Subject'] = "Your ALIF ERP Trial Verification Code"
        body = f"""
        <html><body style="font-family: Arial, sans-serif; line-height: 1.6;">
            <div style="max-width: 600px; margin: 0 auto; padding: 20px; border: 1px solid #e0e0e0; border-radius: 5px;">
                <h2 style="color: #4a6fa5; text-align: center;">ALIF ERP Trial Access</h2>
                <p>Your verification code is:</p>
                <div style="text-align: center; margin: 20px 0;">
                    <span style="font-size: 24px; background-color: #f0f0f0; padding: 10px 20px; border-radius: 4px; letter-spacing: 5px; font-weight: bold;">{otp}</span>
                </div>
                <p>This code expires in 10 minutes.</p>
                <hr style="border: none; border-top: 1px solid #e0e0e0; margin: 20px 0;">
                <p style="font-size: 12px; color: #777; text-align: center;">© 2025 ALIF ERP</p>
            </div>
        </body></html>
        """
        msg.attach(MIMEText(body, 'html'))
        server = smtplib.SMTP(EMAIL_HOST, EMAIL_PORT)
        server.starttls()
        server.login(EMAIL_USER, EMAIL_PASSWORD)
        server.send_message(msg)
        server.quit()
        return True
    except Exception as e:
        print(f"Error sending email: {e}")
        return False


def initialize_user_database(user_db_name):
    """Create a new per-user database and apply the schema."""
    try:
        conn = mysql.connector.connect(
            host=DB_HOST,
            user=DB_USERNAME,
            password=DB_PASSWORD
        )
        cursor = conn.cursor()
        cursor.execute(f"CREATE DATABASE IF NOT EXISTS {user_db_name}")
        cursor.execute(f"USE {user_db_name}")

        schema_path = os.path.join(os.getcwd(), "my_database_schema.sql")
        if not os.path.exists(schema_path):
            print(f"Schema file not found at {schema_path}")
            st.error("Database schema file not found!")
            return False

        with open(schema_path, "r") as sql_file:
            sql_script = sql_file.read()

        for statement in sql_script.split(';'):
            statement = statement.strip()
            if statement:
                try:
                    cursor.execute(statement)
                except Error as e:
                    print(f"Schema statement error: {e}")

        conn.commit()
        cursor.close()
        conn.close()
        return True
    except Error as e:
        print(f"Error initializing user database: {e}")
        traceback.print_exc()
        return False


def register_trial_user(username, password, full_name, email):
    """Register a new trial user with their own isolated database."""
    try:
        main_conn = mysql.connector.connect(
            host=DB_HOST,
            user=DB_USERNAME,
            password=DB_PASSWORD,
            database=DB_NAME
        )
        if not main_conn:
            st.error("Could not connect to main database")
            return False, None

        cursor = main_conn.cursor()

        cursor.execute("SELECT COUNT(*) FROM users WHERE username = %s", (username,))
        if cursor.fetchone()[0] > 0:
            st.error("Username already exists. Please choose another.")
            cursor.close()
            main_conn.close()
            return False, None

        password_hash = hashlib.sha256(password.encode()).hexdigest()
        cursor.execute("""
            INSERT INTO users (username, password_hash, full_name, email, role)
            VALUES (%s, %s, %s, %s, %s)
        """, (username, password_hash, full_name, email, 'trial'))
        user_id = cursor.lastrowid

        user_db_name = f"user_{user_id}_db"
        if not initialize_user_database(user_db_name):
            raise Exception("Failed to initialize user database")

        start_date = datetime.now()
        end_date = start_date + timedelta(days=TRIAL_PERIOD_DAYS)

        cursor.execute("""
            INSERT INTO trials (user_id, start_date, end_date, is_active)
            VALUES (%s, %s, %s, TRUE)
        """, (user_id, start_date, end_date))

        cursor.execute("""
            INSERT INTO user_databases (user_id, db_name, expiration_date)
            VALUES (%s, %s, %s)
        """, (user_id, user_db_name, end_date))

        modules = _get_modules()
        for module in modules:
            cursor.execute("""
                INSERT INTO user_permissions (user_id, module_name, has_access)
                VALUES (%s, %s, %s)
            """, (user_id, module, True))

        # Mirror user record to their own DB
        user_conn = mysql.connector.connect(
            host=DB_HOST,
            user=DB_USERNAME,
            password=DB_PASSWORD,
            database=user_db_name
        )
        user_cursor = user_conn.cursor()
        user_cursor.execute("""
            INSERT INTO users (user_id, username, password_hash, full_name, email, role)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (user_id, username, password_hash, full_name, email, 'trial'))
        for module in modules:
            user_cursor.execute("""
                INSERT INTO user_permissions (user_id, module_name, has_access)
                VALUES (%s, %s, %s)
            """, (user_id, module, True))
        user_conn.commit()
        user_cursor.close()
        user_conn.close()

        main_conn.commit()
        cursor.close()
        main_conn.close()
        return True, user_id

    except Error as e:
        print(f"Error registering trial user: {e}")
        traceback.print_exc()
        if 'main_conn' in locals() and main_conn.is_connected():
            main_conn.rollback()
            cursor.close()
            main_conn.close()
        return False, None


def check_trial_status(user_id):
    """Returns (is_active, info_dict). Always queries the main DB."""
    conn = get_initial_db_connection()
    if conn:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                SELECT * FROM trials
                WHERE user_id = %s AND is_active = TRUE AND end_date > NOW()
            """, (user_id,))
            trial = cursor.fetchone()
            if trial:
                now = datetime.now()
                days_left = (trial['end_date'] - now).days + 1
                return True, {
                    'active': True,
                    'days_left': days_left,
                    'end_date': trial['end_date'].strftime('%Y-%m-%d')
                }
            cursor.execute("SELECT * FROM trials WHERE user_id = %s", (user_id,))
            expired = cursor.fetchone()
            if expired:
                return False, {'active': False, 'message': "Your trial period has expired"}
            return False, {'active': False, 'message': "No trial found for this user"}
        except Error as e:
            print(f"Error checking trial status: {e}")
            return False, {'active': False, 'message': f"Database error: {str(e)}"}
        finally:
            cursor.close()
            conn.close()
    return False, {'active': False, 'message': "Database connection error"}


def deactivate_expired_trials():
    conn = get_initial_db_connection()
    if conn:
        cursor = conn.cursor()
        try:
            cursor.execute("""
                UPDATE trials SET is_active = FALSE
                WHERE end_date < NOW() AND is_active = TRUE
            """)
            conn.commit()
            return cursor.rowcount
        except Error as e:
            print(f"Error deactivating expired trials: {e}")
            return 0
        finally:
            cursor.close()
            conn.close()
    return 0


def cleanup_expired_databases():
    conn = get_initial_db_connection()
    if conn:
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT user_id, db_name FROM user_databases WHERE expiration_date < NOW()")
            expired_dbs = cursor.fetchall()
            for user_id, db_name in expired_dbs:
                try:
                    cursor.execute(f"DROP DATABASE IF EXISTS {db_name}")
                    cursor.execute("DELETE FROM user_databases WHERE user_id = %s", (user_id,))
                except Error as e:
                    print(f"Error dropping {db_name}: {e}")
            conn.commit()
        except Error as e:
            print(f"Error cleaning up expired databases: {e}")
        finally:
            cursor.close()
            conn.close()


def show_signup_page():
    """2-step signup UI: collect info → OTP verification → success."""
    st.title("Start Your 3-Day Free Trial")

    st.markdown("""
        <style>
        .trial-info {
            background-color: #f8f9fa;
            border-left: 4px solid #4a6fa5;
            padding: 15px;
            margin: 20px 0;
            border-radius: 4px;
        }
        .trial-info h3 { color: #4a6fa5; margin: 0 0 10px 0; font-size: 18px; }
        .trial-info ul { margin: 0; padding-left: 20px; }
        .trial-info li { margin-bottom: 5px; }
        </style>
    """, unsafe_allow_html=True)

    if "signup_step" not in st.session_state:
        st.session_state.signup_step = 1
    if "signup_data" not in st.session_state:
        st.session_state.signup_data = {}

    st.markdown("""
        <div class="trial-info">
            <h3>What's included in your trial:</h3>
            <ul>
                <li>Full access to all ERP modules for 3 days</li>
                <li>Admin privileges to explore all features</li>
                <li>No credit card required</li>
                <li>Trial expires automatically after 3 days</li>
            </ul>
        </div>
    """, unsafe_allow_html=True)

    if st.session_state.signup_step == 1:
        with st.form("signup_form"):
            st.subheader("Create Your Account")
            col1, col2 = st.columns(2)
            with col1:
                username = st.text_input("Username*", key="signup_username")
                email = st.text_input("Email Address*", key="signup_email")
            with col2:
                full_name = st.text_input("Full Name*", key="signup_full_name")
                password = st.text_input("Password*", type="password", key="signup_password")
            agree = st.checkbox("I agree to the Terms of Service and Privacy Policy")
            submitted = st.form_submit_button("Next: Verify Email")

            if submitted:
                if not (username and email and full_name and password):
                    st.error("All fields are required")
                elif not agree:
                    st.error("You must agree to the Terms of Service")
                elif len(password) < 6:
                    st.error("Password must be at least 6 characters")
                elif "@" not in email or "." not in email:
                    st.error("Please enter a valid email address")
                elif is_username_registered(username):
                    st.error("Username already exists. Please choose another.")
                elif is_email_registered(email):
                    st.error("Email already registered. Please use another email.")
                else:
                    st.session_state.signup_data = {
                        "username": username, "email": email,
                        "full_name": full_name, "password": password
                    }
                    otp = generate_otp()
                    if save_otp(email, otp):
                        send_otp_email(email, otp)
                        st.session_state.signup_step = 2
                        st.rerun()
                    else:
                        st.error("Error saving verification code. Please try again.")

    elif st.session_state.signup_step == 2:
        st.subheader("Email Verification")
        st.write(f"We've sent a verification code to **{st.session_state.signup_data['email']}**")

        with st.form("otp_form"):
            otp_input = st.text_input("Enter verification code", max_chars=6)
            col1, col2 = st.columns(2)
            with col1:
                back_button = st.form_submit_button("Back")
            with col2:
                verify_button = st.form_submit_button("Verify & Create Account")

            if back_button:
                st.session_state.signup_step = 1
                st.rerun()

            if verify_button:
                if not otp_input:
                    st.error("Please enter the verification code")
                elif verify_otp(st.session_state.signup_data['email'], otp_input):
                    success, user_id = register_trial_user(
                        st.session_state.signup_data['username'],
                        st.session_state.signup_data['password'],
                        st.session_state.signup_data['full_name'],
                        st.session_state.signup_data['email']
                    )
                    if success:
                        st.session_state.signup_step = 3
                        st.rerun()
                    else:
                        st.error("Failed to create your account. Please try again.")
                else:
                    st.error("Invalid or expired verification code")

    elif st.session_state.signup_step == 3:
        st.success("Your trial account has been created successfully!")
        st.info(f"Your 3-day trial starts now. Log in with username: **{st.session_state.signup_data['username']}**")
        if st.button("Go to Login"):
            st.session_state.signup_step = 1
            st.session_state.signup_data = {}
            st.session_state.show_trial_signup = False
            st.session_state.page = "Login"
            st.rerun()


def show_trial_banner():
    """Show trial days-remaining banner in sidebar for trial users."""
    if "user" not in st.session_state or not st.session_state.get("logged_in", False):
        return
    if st.session_state.user.get("role") != "trial":
        return
    user_id = st.session_state.user.get("user_id")
    is_active, trial_info = check_trial_status(user_id)
    if is_active:
        days_left = trial_info.get('days_left', 0)
        end_date = trial_info.get('end_date', 'Unknown')
        color = "#ff5252" if days_left <= 1 else "#4a6fa5"
        st.sidebar.markdown(f"""
            <div style="background-color: {color}; color: white; padding: 8px 12px;
                        border-radius: 8px; margin: 8px 0; font-size: 13px;">
                <strong>Trial:</strong> {days_left} day{'s' if days_left != 1 else ''} left
                (expires {end_date})
            </div>
        """, unsafe_allow_html=True)


def cleanup_expired_data():
    """Cleanup expired OTPs and deactivate/drop expired trial DBs."""
    conn = get_initial_db_connection()
    if conn:
        cursor = conn.cursor()
        try:
            cursor.execute("DELETE FROM email_verification WHERE expires_at < NOW()")
            conn.commit()
        except Error as e:
            print(f"Error cleaning up expired OTPs: {e}")
        finally:
            cursor.close()
            conn.close()
    deactivated = deactivate_expired_trials()
    if deactivated > 0:
        print(f"Deactivated {deactivated} expired trials")
    cleanup_expired_databases()


# Initialize on import
create_trial_tables()
cleanup_expired_data()
