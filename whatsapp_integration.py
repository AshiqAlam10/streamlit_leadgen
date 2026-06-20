import pandas as pd
import streamlit as st
from attendance import fetch_employees
from user_auth import has_module_access
from database import get_or_create_customer, add_new_employee, get_db_connection
from twilio.rest import Client
import os

# Twilio Configuration
TWILIO_ACCOUNT_SID = "your_account_sid"  # Replace with your Twilio Account SID
TWILIO_AUTH_TOKEN = "your_auth_token"    # Replace with your Twilio Auth Token
TWILIO_PHONE_NUMBER = "whatsapp:+14155238886"  # Replace with your Twilio WhatsApp number

def go_to_page(page_name):
    """Navigate to a specific page with access control"""
    if page_name == "Home" and st.session_state.get("logged_in", False):
        st.session_state.page = page_name
        st.rerun()
    elif has_module_access(page_name):
        st.session_state.page = page_name
        st.rerun()
    else:
        st.error(f"🚫 Access denied. You don't have permission to access {page_name}.")

def fetch_customers():
    """Fetch all customers from the database"""
    conn = get_db_connection()
    customers = []
    if conn:
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT id, customer_name, customer_number FROM customers")
            customers = cursor.fetchall()
        except Exception as e:
            st.error(f"❌ Error fetching customers: {e}")
        finally:
            conn.close()
    return customers

def process_contact_data(contacts, name_key="name", phone_key="customer_number"):
    """Process contact data to extract name and phone numbers"""
    options = {}
    for contact in contacts:
        if isinstance(contact, dict):
            name = contact.get(name_key, "Unknown")
            phone = contact.get(phone_key, "")
        else:  # Tuple/list format (customers)
            name = contact[1] if len(contact) > 1 else "Unknown"
            phone = contact[2] if len(contact) > 2 else ""
        
        # Clean phone number
        clean_phone = phone.replace(" ", "") if phone else ""
        display_name = f"{name} ({phone})" if phone else f"{name} (No Number)"
        options[display_name] = clean_phone
    
    return options

def add_contact_form(contact_type, add_function):
    """Generic form for adding contacts with improved UI"""
    with st.expander(f"➕ Add New {contact_type}", expanded=False):
        col1, col2 = st.columns(2)
        
        with col1:
            name = st.text_input(f"{contact_type} Name", 
                               key=f"new_{contact_type.lower()}_name",
                               placeholder=f"Enter {contact_type.lower()} name")
        
        with col2:
            phone = st.text_input("WhatsApp Number", 
                                key=f"new_{contact_type.lower()}_phone",
                                placeholder="+923xxxxxxxxx")
        
        if st.button(f"➕ Add {contact_type}", key=f"add_{contact_type.lower()}_btn", 
                    use_container_width=True, type="primary"):
            if name.strip():
                try:
                    if contact_type == "Employee":
                        add_function(name.strip(), phone.strip())
                    else:  # Customer
                        customer_id = add_function(name.strip())
                        # Update phone if provided
                        if phone.strip():
                            conn = get_db_connection()
                            if conn:
                                try:
                                    cursor = conn.cursor()
                                    cursor.execute("UPDATE customers SET customer_number = %s WHERE id = %s", 
                                                 (phone.strip(), customer_id))
                                    conn.commit()
                                finally:
                                    conn.close()
                    
                    st.success(f"✅ {contact_type} '{name}' added successfully!")
                    st.rerun()
                except Exception as e:
                    st.error(f"❌ Error adding {contact_type.lower()}: {e}")
            else:
                st.warning(f"⚠️ Please enter {contact_type.lower()} name.")

def send_whatsapp_message(phone, message, media_url=None):
    """Send WhatsApp message using Twilio API"""
    try:
        client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
        
        # Format phone number for WhatsApp
        to_number = f"whatsapp:{phone}" if not phone.startswith("whatsapp:") else phone
        
        # Prepare message parameters
        message_params = {
            'body': message,
            'from_': TWILIO_PHONE_NUMBER,
            'to': to_number
        }
        
        # Add media if provided
        if media_url:
            message_params['media_url'] = [media_url]
        
        # Send message
        twilio_message = client.messages.create(**message_params)
        
        # Log success
        log_entry = f"✅ Message sent to {phone}: {message[:50]}{'...' if len(message) > 50 else ''}"
        if media_url:
            log_entry += f" (📎 with media)"
        
        # Initialize logs if not exists
        if "whatsapp_logs" not in st.session_state:
            st.session_state["whatsapp_logs"] = []
            
        if log_entry not in st.session_state["whatsapp_logs"]:
            st.session_state["whatsapp_logs"].append(log_entry)
        
        return True
        
    except Exception as e:
        log_entry = f"❌ Failed to send to {phone}: {str(e)[:100]}{'...' if len(str(e)) > 100 else ''}"
        if "whatsapp_logs" not in st.session_state:
            st.session_state["whatsapp_logs"] = []
        if log_entry not in st.session_state["whatsapp_logs"]:
            st.session_state["whatsapp_logs"].append(log_entry)
        return False

def whatsapp_page():
    """Main WhatsApp messaging page with improved UI"""
    # Sidebar
    with st.sidebar:
        st.title("🏢 ALIF ERP")
        st.markdown("---")
        if st.button("🏠 Back to Home", use_container_width=True):
            go_to_page("Home")
    
    # Main page header
    st.title("📱 WhatsApp Messaging Center")
    st.markdown("Send WhatsApp messages to employees, customers, or any phone number using Twilio.")
    
    # Initialize session state
    if "whatsapp_logs" not in st.session_state:
        st.session_state["whatsapp_logs"] = []

    # Contact selection section
    st.markdown("## 👥 Select Recipients")
    
    # Create tabs for Employees and Customers
    tab1, tab2 = st.tabs(["👷 Employees", "👤 Customers"])

    selected_numbers = set()

    with tab1:
        st.markdown("### Employee Messaging")
        
        # Add employee form
        add_contact_form("Employee", add_new_employee)
        
        # Fetch and display employees
        employees = fetch_employees()
        if employees:
            emp_options = process_contact_data(employees, "name", "whatsapp_number")
            if emp_options:
                selected_employees = st.multiselect(
                    "📌 Select Employees", 
                    list(emp_options.keys()), 
                    key="employee_select",
                    help="Select one or more employees to send messages to"
                )
                
                # Add selected employee numbers
                for emp in selected_employees:
                    phone = emp_options.get(emp)
                    if phone:
                        selected_numbers.add(phone)
            else:
                st.info("ℹ️ No employees with phone numbers found.")
        else:
            st.warning("⚠️ No employees found in the database.")

    with tab2:
        st.markdown("### Customer Messaging")
        
        # Add customer form
        add_contact_form("Customer", get_or_create_customer)
        
        # Fetch and display customers
        customers = fetch_customers()
        if customers:
            cust_options = process_contact_data(customers)
            if cust_options:
                selected_customers = st.multiselect(
                    "📌 Select Customers", 
                    list(cust_options.keys()), 
                    key="customer_select",
                    help="Select one or more customers to send messages to"
                )
                
                # Add selected customer numbers
                for cust in selected_customers:
                    phone = cust_options.get(cust)
                    if phone:
                        selected_numbers.add(phone)
            else:
                st.info("ℹ️ No customers with phone numbers found.")
        else:
            st.warning("⚠️ No customers found in the database.")

    # Manual phone number input
    st.markdown("### 📞 Manual Phone Number")
    phone_input = st.text_input(
        "Enter Phone Number Manually", 
        key="manual_phone_input",
        placeholder="+923xxxxxxxxx",
        help="Enter a phone number directly (with country code)"
    )
    if phone_input.strip():
        selected_numbers.add(phone_input.strip())

    # Display selected recipients
    if selected_numbers:
        st.markdown("### 📋 Selected Recipients")
        recipient_list = ", ".join(selected_numbers)
        st.info(f"📱 **{len(selected_numbers)} recipient(s):** {recipient_list}")

    # Message composition section
    st.markdown("## ✍️ Compose Message")
    
    col1, col2 = st.columns([3, 1])
    
    with col1:
        message = st.text_area(
            "Message Content", 
            key="message_input",
            height=120,
            placeholder="Type your WhatsApp message here...",
            help="Write your message content"
        )
    
    with col2:
        st.markdown("**Message Info**")
        if message:
            char_count = len(message)
            st.metric("Characters", char_count)
            if char_count > 1600:
                st.warning("⚠️ Message is very long")
        else:
            st.metric("Characters", 0)

    # File upload for media
    st.markdown("### 📎 Media Attachment (Optional)")
    uploaded_file = st.file_uploader(
        "Upload Media File", 
        type=['pdf', 'jpg', 'jpeg', 'png', 'gif', 'mp4'],
        help="Upload a media file to send with your message"
    )
    
    media_url = None
    if uploaded_file:
        st.success(f"📎 File uploaded: {uploaded_file.name}")
        media_url = st.text_input(
            "Media URL (after uploading to cloud)", 
            placeholder="https://example.com/your-file.pdf",
            help="Paste the public URL of your uploaded file"
        )
    st.divider()
    # Send message section
    # st.markdown("### 🚀 Send Message")
    
    col1, col2, col3 = st.columns([2, 1, 1])
    
    with col1:
        send_button = st.button(
            "🚀 Send WhatsApp Message", 
            key="send_message_btn",
            type="primary",
            use_container_width=True
        )
    
    with col2:
        if selected_numbers:
            st.metric("Recipients", len(selected_numbers))
    
    with col3:
        if message:
            st.metric("Message Length", len(message))

    # Send message logic
    if send_button:
        if not selected_numbers:
            st.warning("⚠️ Please select recipients or enter a phone number.")
        elif not message.strip():
            st.warning("⚠️ Message content cannot be empty.")
        else:
            # Progress bar
            progress_bar = st.progress(0)
            status_text = st.empty()
            
            # Send messages
            success_count = 0
            total_contacts = len(selected_numbers)
            
            for i, phone in enumerate(selected_numbers):
                status_text.text(f"Sending to {phone}...")
                if send_whatsapp_message(phone, message, media_url):
                    success_count += 1
                progress_bar.progress((i + 1) / total_contacts)
            
            # Clear progress indicators
            progress_bar.empty()
            status_text.empty()
            
            # Show results
            if success_count == 0:
                st.error(f"❌ Failed to send messages to all {total_contacts} contacts! Check your Twilio configuration and logs below.")
            elif success_count == total_contacts:
                st.success(f"✅ Messages sent successfully to all {total_contacts} contacts!")
                st.balloons()
            else:
                st.warning(f"⚠️ Messages sent to {success_count}/{total_contacts} contacts. Some failed - check logs below.")
    st.divider()
    # Message logs section
    st.markdown("### 📜 Message Logs")
    logs = st.session_state.get("whatsapp_logs", [])
    
    if logs:
        col1, col2 = st.columns([3, 1])
        
        with col1:
            st.markdown(f"**Recent Activity** ({len(logs)} entries)")
        
        with col2:
            if st.button("🗑️ Clear Logs", key="clear_logs_btn"):
                st.session_state["whatsapp_logs"] = []
                st.rerun()
        
        # Display logs in a better format
        log_df = pd.DataFrame(logs[::-1], columns=["Activity"])
        st.dataframe(log_df, use_container_width=True, hide_index=True)
    else:
        st.info("📝 No messages sent yet. Your activity will appear here.")

if __name__ == "__main__":
    whatsapp_page()