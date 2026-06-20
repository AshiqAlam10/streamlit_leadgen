import streamlit as st
from database import *
from database import create_users_table, get_available_modules
import hashlib
import mysql.connector
from mysql.connector import Error
import pandas as pd
import json
import os
from datetime import datetime, timedelta
import uuid

SESSION_DIR = "sessions"
os.makedirs(SESSION_DIR, exist_ok=True)


def get_browser_id():
    browser_id_param = st.query_params.get('browser_id')
    if browser_id_param:
        st.session_state.browser_id = browser_id_param
        return browser_id_param
    if "browser_id" in st.session_state:
        return st.session_state.browser_id
    browser_id = str(uuid.uuid4())
    st.session_state.browser_id = browser_id
    params = dict(st.query_params.to_dict())
    params['browser_id'] = browser_id
    st.query_params.update(params)
    return browser_id


def login_user(username, password, branch_id=None):
    """
    Authenticate user. branch_id is ignored — it is read from the DB record.
    Regular/admin users have a branch_id; trial users have branch_id = NULL.
    """
    conn = get_initial_db_connection()
    if conn:
        cursor = conn.cursor(dictionary=True)
        try:
            password_hash = hashlib.sha256(password.encode()).hexdigest()
            cursor.execute("""
                SELECT user_id, username, full_name, role, branch_id
                FROM users
                WHERE username = %s AND password_hash = %s
            """, (username, password_hash))
            user = cursor.fetchone()

            if user:
                cursor.execute("UPDATE users SET last_login = CURRENT_TIMESTAMP WHERE user_id = %s", (user['user_id'],))
                conn.commit()
                cursor.execute("""
                    SELECT module_name FROM user_permissions
                    WHERE user_id = %s AND has_access = TRUE
                """, (user['user_id'],))
                permissions = cursor.fetchall()
                user['permissions'] = [p['module_name'] for p in permissions]

                browser_id = get_browser_id()
                effective_branch = user.get('branch_id')
                session_token = generate_session_token(user, browser_id, effective_branch)

                st.session_state.auth_token = session_token
                st.session_state.logged_in = True
                st.session_state.user = {
                    'user_id': user['user_id'],
                    'username': user['username'],
                    'full_name': user['full_name'],
                    'role': user['role'],
                    'permissions': user['permissions'],
                    'branch_id': effective_branch
                }
                params = dict(st.query_params.to_dict())
                params['token'] = session_token
                st.query_params.update(params)
                return user, session_token
            return None, None
        except Error as e:
            print(f"Error during login: {e}")
            return None, None
        finally:
            cursor.close()
            conn.close()
    return None, None


def generate_session_token(user, browser_id, branch_id):
    timestamp = datetime.now().timestamp()
    token_raw = f"{user['user_id']}_{browser_id}_{branch_id}_{timestamp}"
    token_hash = hashlib.sha256(token_raw.encode()).hexdigest()

    session_data = {
        'user_id': user['user_id'],
        'username': user['username'],
        'full_name': user['full_name'],
        'role': user['role'],
        'permissions': user['permissions'],
        'branch_id': branch_id,
        'expires': (datetime.now() + timedelta(hours=24)).timestamp()
    }

    conn = get_initial_db_connection()
    if conn:
        cursor = conn.cursor()
        try:
            cursor.execute("DELETE FROM user_sessions WHERE browser_id = %s", (browser_id,))
            cursor.execute("""
                INSERT INTO user_sessions (token, session_data, browser_id, expires)
                VALUES (%s, %s, %s, %s)
            """, (token_hash, json.dumps(session_data), browser_id, session_data['expires']))
            conn.commit()
            with open(os.path.join(SESSION_DIR, f"{browser_id}.json"), "w") as f:
                json.dump({'token': token_hash, 'session_data': session_data,
                           'browser_id': browser_id, 'expires': session_data['expires']}, f)
        except Error as e:
            print(f"Error storing session: {e}")
        finally:
            cursor.close()
            conn.close()
    return token_hash


def validate_session(token):
    if not token:
        return None
    browser_id = get_browser_id()
    conn = get_initial_db_connection()
    if conn:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                SELECT session_data, expires FROM user_sessions
                WHERE token = %s AND browser_id = %s
            """, (token, browser_id))
            session = cursor.fetchone()
            if session and float(session['expires']) > datetime.now().timestamp():
                session_data = json.loads(session['session_data'])
                if 'branch_id' in session_data:
                    return session_data
                cursor.execute("DELETE FROM user_sessions WHERE token = %s", (token,))
                conn.commit()
            else:
                if session:
                    cursor.execute("DELETE FROM user_sessions WHERE token = %s", (token,))
                    conn.commit()
                session_file = os.path.join(SESSION_DIR, f"{browser_id}.json")
                if os.path.exists(session_file):
                    os.remove(session_file)
        except Error as e:
            print(f"Error validating session: {e}")
        finally:
            cursor.close()
            conn.close()

    session_file = os.path.join(SESSION_DIR, f"{browser_id}.json")
    if os.path.exists(session_file):
        try:
            with open(session_file, "r") as f:
                file_data = json.load(f)
            token_from_file = file_data.get('token')
            session_data = file_data.get('session_data')
            expires = file_data.get('expires')
            if token_from_file == token and expires > datetime.now().timestamp():
                if 'branch_id' in session_data:
                    return session_data
                os.remove(session_file)
            elif expires <= datetime.now().timestamp():
                os.remove(session_file)
        except Exception as e:
            print(f"Error recovering session from file: {e}")
    return None


def check_session():
    browser_id = get_browser_id()
    token_param = st.query_params.get('token')
    token = st.session_state.get("auth_token") or token_param

    if token:
        session_data = validate_session(token)
        if session_data:
            if "auth_token" not in st.session_state:
                st.session_state.auth_token = token
            st.session_state.logged_in = True
            st.session_state.user = {
                'user_id': session_data['user_id'],
                'username': session_data['username'],
                'full_name': session_data['full_name'],
                'role': session_data['role'],
                'permissions': session_data['permissions'],
                'branch_id': session_data['branch_id']
            }
            if not token_param:
                params = dict(st.query_params.to_dict())
                params['token'] = token
                st.query_params.update(params)
            if "page" not in st.session_state or st.session_state.page == "Login":
                st.session_state.page = "Home"
            return True

    session_file = os.path.join(SESSION_DIR, f"{browser_id}.json")
    if os.path.exists(session_file):
        try:
            with open(session_file, "r") as f:
                file_data = json.load(f)
            token_from_file = file_data.get('token')
            session_data = file_data.get('session_data')
            expires = file_data.get('expires')
            if expires > datetime.now().timestamp() and 'branch_id' in session_data:
                st.session_state.auth_token = token_from_file
                st.session_state.logged_in = True
                st.session_state.user = {
                    'user_id': session_data['user_id'],
                    'username': session_data['username'],
                    'full_name': session_data['full_name'],
                    'role': session_data['role'],
                    'permissions': session_data['permissions'],
                    'branch_id': session_data['branch_id']
                }
                params = dict(st.query_params.to_dict())
                params['token'] = token_from_file
                st.query_params.update(params)
                if "page" not in st.session_state or st.session_state.page == "Login":
                    st.session_state.page = "Home"
                return True
            else:
                os.remove(session_file)
        except Exception as e:
            print(f"Error recovering session from file: {e}")
    return False


def add_user(username, password, full_name, email, role, branch_id=None, permissions=None):
    conn = get_initial_db_connection()
    if conn:
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT COUNT(*) FROM users WHERE username = %s", (username,))
            if cursor.fetchone()[0] > 0:
                return False, "Username already exists"
            password_hash = hashlib.sha256(password.encode()).hexdigest()
            cursor.execute("""
                INSERT INTO users (username, password_hash, full_name, email, role, branch_id)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (username, password_hash, full_name, email, role, branch_id))
            user_id = cursor.lastrowid

            if permissions:
                for module, has_access in permissions.items():
                    cursor.execute("""
                        INSERT INTO user_permissions (user_id, module_name, has_access)
                        VALUES (%s, %s, %s)
                    """, (user_id, module, has_access))
            else:
                for module in get_available_modules():
                    default_access = True if role == 'admin' else (module not in ["Dashboard", "Purchase", "Sales", "Credit Sales"])
                    cursor.execute("""
                        INSERT INTO user_permissions (user_id, module_name, has_access)
                        VALUES (%s, %s, %s)
                    """, (user_id, module, default_access))
            conn.commit()
            return True, "User created successfully"
        except Error as e:
            print(f"Error adding user: {e}")
            return False, f"Database error: {str(e)}"
        finally:
            cursor.close()
            conn.close()
    return False, "Database connection error"


def get_all_users(branch_id=None):
    conn = get_initial_db_connection()
    if conn:
        cursor = conn.cursor(dictionary=True)
        try:
            if branch_id:
                cursor.execute("""
                    SELECT user_id, username, full_name, email, role, created_at, last_login
                    FROM users WHERE branch_id = %s ORDER BY username
                """, (branch_id,))
            else:
                cursor.execute("""
                    SELECT user_id, username, full_name, email, role, created_at, last_login
                    FROM users ORDER BY username
                """)
            users = cursor.fetchall()
            for user in users:
                cursor.execute("""
                    SELECT module_name, has_access FROM user_permissions WHERE user_id = %s
                """, (user['user_id'],))
                permissions = cursor.fetchall()
                user['permissions'] = {p['module_name']: p['has_access'] for p in permissions}
            return users
        except Error as e:
            print(f"Error fetching users: {e}")
            return []
        finally:
            cursor.close()
            conn.close()
    return []


def delete_user(user_id, branch_id=None):
    conn = get_initial_db_connection()
    if conn:
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT role FROM users WHERE user_id = %s", (user_id,))
            user = cursor.fetchone()
            if user and user[0] == 'admin':
                return False, "Cannot delete the main admin user"
            if branch_id:
                cursor.execute("DELETE FROM users WHERE user_id = %s AND branch_id = %s", (user_id, branch_id))
            else:
                cursor.execute("DELETE FROM users WHERE user_id = %s", (user_id,))
            conn.commit()
            if cursor.rowcount > 0:
                return True, "User deleted successfully"
            return False, "User not found"
        except Error as e:
            print(f"Error deleting user: {e}")
            return False, f"Error: {str(e)}"
        finally:
            cursor.close()
            conn.close()
    return False, "Database connection error"


def update_user(user_id, full_name, email, role, branch_id=None, permissions=None, new_password=None):
    conn = get_initial_db_connection()
    if conn:
        cursor = conn.cursor(dictionary=True)
        try:
            messages = []
            cursor.execute("SELECT full_name, email, role FROM users WHERE user_id = %s", (user_id,))
            current = cursor.fetchone()
            if not current:
                return False, "User not found"

            if current['full_name'] != full_name or current['email'] != email or current['role'] != role:
                cursor.execute("UPDATE users SET full_name = %s, email = %s, role = %s WHERE user_id = %s",
                               (full_name, email, role, user_id))
                messages.append("Profile updated")

            if new_password:
                password_hash = hashlib.sha256(new_password.encode()).hexdigest()
                cursor.execute("UPDATE users SET password_hash = %s WHERE user_id = %s", (password_hash, user_id))
                messages.append("Password changed")

            if permissions is not None:
                cursor.execute("SELECT module_name, has_access FROM user_permissions WHERE user_id = %s", (user_id,))
                current_perms = {row['module_name']: row['has_access'] for row in cursor.fetchall()}
                changed = False
                for module, has_access in permissions.items():
                    if current_perms.get(module) != has_access:
                        cursor.execute("""
                            INSERT INTO user_permissions (user_id, module_name, has_access)
                            VALUES (%s, %s, %s)
                            ON DUPLICATE KEY UPDATE has_access = VALUES(has_access)
                        """, (user_id, module, has_access))
                        changed = True
                if changed:
                    messages.append("Permissions updated")

            conn.commit()
            return (True, ", ".join(messages)) if messages else (False, "No changes were made")
        except Error as e:
            print(f"Error updating user: {e}")
            return False, f"Error: {str(e)}"
        finally:
            cursor.close()
            conn.close()
    return False, "Database connection error"


def show_login_page():
    if check_session():
        return

    # Show trial signup if requested
    if st.session_state.get("show_trial_signup", False):
        try:
            from trial_management import show_signup_page
            show_signup_page()
        except ImportError:
            st.error("Trial management module not available.")
        if st.button("← Back to Login"):
            st.session_state.show_trial_signup = False
            st.rerun()
        return

    st.title("ALIF ERP - Login")

    st.markdown("""
        <style>
        [data-testid="stAppViewContainer"] {
            background: linear-gradient(90deg, #536ab8, #f3d495, #536ab8) !important;
            background-size: cover;
            background-attachment: fixed;
            font-family: 'Inter', sans-serif;
        }
        .stButton>button {
            width: auto;
            min-width: 150px;
            background: linear-gradient(to right, #667eea, #764ba2);
            color: white;
            padding: 12px 20px;
            font-size: 16px;
            font-weight: 600;
            border: none;
            border-radius: 12px;
            transition: all 0.3s ease;
            cursor: pointer;
            box-shadow: 0 4px 15px rgba(102, 126, 234, 0.4);
            letter-spacing: 0.5px;
            margin: 10px auto;
        }
        .stButton>button:hover {
            transform: translateY(-2px);
            box-shadow: 0 8px 20px rgba(102, 126, 234, 0.6);
        }
        .stTextInput>div>div>input {
            border-radius: 12px;
            border: 2px solid #e0e0e0;
            padding: 14px 16px;
            font-size: 15px;
            background-color: #f8f9fa;
            transition: all 0.3s ease;
        }
        .divider {
            display: flex;
            align-items: center;
            margin: 20px 0;
            color: #bdc3c7;
            font-size: 13px;
        }
        .divider::before, .divider::after {
            content: "";
            flex: 1;
            border-bottom: 1px solid #e0e0e0;
            margin: 0 10px;
        }
        </style>
    """, unsafe_allow_html=True)

    tabs = st.tabs(["Login", "Start Free Trial"])

    with tabs[0]:
        with st.form("login_form"):
            col1, col2, col3 = st.columns([1, 2, 1])
            with col2:
                username = st.text_input("Username", placeholder="Enter your username", max_chars=30, key="username_input")
                password = st.text_input("Password", type="password", placeholder="Enter your password", max_chars=30, key="password_input")
                submitted = st.form_submit_button("Sign In")
                st.markdown('<div class="divider">ALIF ERP © 2025 | Version 2.0.0</div>', unsafe_allow_html=True)

            if submitted:
                if username and password:
                    user, session_token = login_user(username, password)
                    if user:
                        st.session_state.logged_in = True
                        st.session_state.user = {
                            'user_id': user['user_id'],
                            'username': user['username'],
                            'full_name': user['full_name'],
                            'role': user['role'],
                            'permissions': user['permissions'],
                            'branch_id': user.get('branch_id')
                        }
                        st.session_state.auth_token = session_token
                        st.session_state.page = "Home"
                        st.rerun()
                    else:
                        st.error("Invalid credentials. Please try again.")
                else:
                    st.warning("Please enter both username and password")

    with tabs[1]:
        st.markdown("### Start your 3-day free trial")
        st.markdown("Get full access to ALIF ERP for **3 days** — no credit card required.")
        if st.button("Create Trial Account", key="goto_signup"):
            st.session_state.show_trial_signup = True
            st.rerun()


def show_user_management():
    st.title("User Management")
    if not st.session_state.get("logged_in") or st.session_state.user.get("role") != "admin":
        st.error("Access denied. Admin privileges required.")
        return

    tab1, tab2, tab3, tab4 = st.tabs(["User List", "Add User", "Edit User", "Manage Branches"])

    with tab1:
        st.subheader("Current Users")
        users = get_all_users()
        if users:
            users_display = [{k: v for k, v in u.items() if k != 'permissions'} for u in users]
            users_df = pd.DataFrame(users_display)
            if 'created_at' in users_df.columns:
                users_df['created_at'] = pd.to_datetime(users_df['created_at']).dt.strftime('%Y-%m-%d %H:%M')
            if 'last_login' in users_df.columns:
                users_df['last_login'] = pd.to_datetime(users_df['last_login']).dt.strftime('%Y-%m-%d %H:%M')
            st.table(users_df)

            with st.expander("Delete User"):
                user_to_delete = st.selectbox("Select user to delete:",
                    options=[f"{u['username']} ({u['full_name']})" for u in users],
                    key="delete_user_select")
                if st.button("Delete Selected User"):
                    selected_username = user_to_delete.split(" ")[0]
                    user_id = next((u['user_id'] for u in users if u['username'] == selected_username), None)
                    if user_id:
                        success, message = delete_user(user_id)
                        st.success(message) if success else st.error(message)
                        if success:
                            st.rerun()
        else:
            st.info("No users found")

    with tab2:
        st.subheader("Add New User")
        with st.form("add_user_form"):
            col1, col2 = st.columns(2)
            with col1:
                new_username = st.text_input("Username")
                new_password = st.text_input("Password", type="password")
            with col2:
                new_fullname = st.text_input("Full Name")
                new_email = st.text_input("Email")
            new_role = st.selectbox("Role", options=["admin", "employee"])

            branches = fetch_branches()
            selected_branch_id = None
            if branches:
                branch_options = {f"{b[1]} (ID: {b[0]})": b[0] for b in branches}
                selected_branch_label = st.selectbox("Assign to Branch", options=list(branch_options.keys()))
                selected_branch_id = branch_options[selected_branch_label]
            else:
                st.warning("No branches found. Add a branch first.")

            st.subheader("Module Access Permissions")
            modules = get_available_modules()
            permissions = {}
            perm_cols = st.columns(3)
            for idx, module in enumerate(modules):
                col = perm_cols[idx % 3]
                default_val = True if new_role == "admin" else (module not in ["Dashboard", "Purchase", "Sales", "Credit Sales"])
                permissions[module] = col.checkbox(f"{module}", value=default_val, key=f"add_perm_{module}")

            if st.form_submit_button("Add User"):
                if new_username and new_password and new_fullname:
                    success, message = add_user(new_username, new_password, new_fullname, new_email, new_role, selected_branch_id, permissions)
                    if success:
                        st.success(message)
                        st.rerun()
                    else:
                        st.error(message)
                else:
                    st.warning("Username, password and full name are required")

    with tab3:
        st.subheader("Edit User")
        if "edit_success" in st.session_state:
            st.success(st.session_state.pop("edit_success"))

        users = get_all_users()
        if users:
            st.markdown("---")
            user_to_edit = st.selectbox("Select user to edit",
                options=[f"{u['username']} ({u['full_name']})" for u in users],
                key="edit_user_select", label_visibility="collapsed")
            selected_username = user_to_edit.split(" ")[0]
            selected_user = next((u for u in users if u['username'] == selected_username), None)

            if selected_user:
                with st.form("edit_user_form"):
                    col1, col2 = st.columns(2)
                    with col1:
                        edit_fullname = st.text_input("Full Name", value=selected_user['full_name'])
                        change_password = st.checkbox("Change Password")
                        new_password = st.text_input("New Password", type="password") if change_password else None
                    with col2:
                        edit_email = st.text_input("Email", value=selected_user['email'] or "")
                        edit_role = st.selectbox("Role", options=["admin", "employee"],
                            index=0 if selected_user['role'] == 'admin' else 1)

                    st.header("Module Access Permissions")
                    modules = get_available_modules()
                    permissions = {}
                    perm_cols = st.columns(3)
                    for idx, module in enumerate(modules):
                        col = perm_cols[idx % 3]
                        current_permission = selected_user['permissions'].get(module, False)
                        permissions[module] = col.checkbox(f"{module}", value=current_permission,
                            key=f"edit_perm_{module}", disabled=(edit_role == "admin"))

                    if st.form_submit_button("Update User"):
                        if edit_fullname:
                            success, message = update_user(
                                selected_user['user_id'], edit_fullname, edit_email, edit_role,
                                None, permissions, new_password if change_password and new_password else None
                            )
                            if success:
                                st.session_state["edit_success"] = message
                                st.rerun()
                            else:
                                st.error(message)
                        else:
                            st.warning("Full name is required")
        else:
            st.info("No users found")

    with tab4:
        st.header("Manage Branches")
        with st.form("add_branch_form"):
            branch_name = st.text_input("Branch Name")
            branch_location = st.text_input("Branch Location (optional)")
            if st.form_submit_button("Add Branch"):
                if branch_name:
                    success, message = add_branch(branch_name, branch_location)
                    if success:
                        st.success(message)
                        st.rerun()
                    else:
                        st.error(message)
                else:
                    st.warning("Branch name is required.")

        st.markdown("---")
        st.header("Existing Branches")
        branches = fetch_branches()
        if branches:
            for branch in branches:
                branch_id, name, location = branch
                with st.expander(f"Branch: {name}"):
                    new_name = st.text_input(f"New Name for {name}", value=name, key=f"name_{branch_id}")
                    new_location = st.text_input("New Location", value=location or "", key=f"loc_{branch_id}")
                    col1, col2 = st.columns(2)
                    with col1:
                        if st.button("Update", key=f"update_{branch_id}"):
                            if new_name:
                                success, message = update_branch(branch_id, new_name, new_location)
                                if success:
                                    st.success(message)
                                    st.rerun()
                                else:
                                    st.error(message)
                            else:
                                st.warning("Branch name cannot be empty.")
                    with col2:
                        confirm = st.checkbox(f"Confirm delete {name}", key=f"confirm_{branch_id}")
                        if confirm and st.button("Delete", key=f"delete_{branch_id}"):
                            success, message = delete_branch(branch_id)
                            if success:
                                st.success(message)
                                st.rerun()
                            else:
                                st.error(message)
        else:
            st.info("No branches found.")


def cleanup_expired_sessions():
    current_time = datetime.now().timestamp()
    for filename in os.listdir(SESSION_DIR):
        if filename.endswith('.json'):
            session_file = os.path.join(SESSION_DIR, filename)
            try:
                with open(session_file, 'r') as f:
                    session_data = json.load(f)
                if session_data.get('expires', 0) < current_time:
                    os.remove(session_file)
            except Exception as e:
                print(f"Error processing session file {filename}: {e}")


def logout_user():
    browser_id = get_browser_id()
    if "auth_token" in st.session_state:
        token = st.session_state.auth_token
        conn = get_initial_db_connection()
        if conn:
            cursor = conn.cursor()
            try:
                cursor.execute("DELETE FROM user_sessions WHERE token = %s", (token,))
                conn.commit()
            except Error as e:
                print(f"Error during logout: {e}")
            finally:
                cursor.close()
                conn.close()
    session_file = os.path.join(SESSION_DIR, f"{browser_id}.json")
    if os.path.exists(session_file):
        os.remove(session_file)
    params = dict(st.query_params.to_dict())
    if 'token' in params:
        del params['token']
        st.query_params.update(params)
    for key in ['logged_in', 'user', 'auth_token', 'page']:
        if key in st.session_state:
            del st.session_state[key]
    st.session_state.page = "Login"
    st.rerun()


def has_module_access(module_name):
    """Check if current user can access a module."""
    if st.session_state.get("logged_in", False) and "user" in st.session_state:
        user = st.session_state.user
        if user.get("role") == "admin":
            return True
        permissions = user.get("permissions", [])
        return module_name in permissions
    return False


cleanup_expired_sessions()
