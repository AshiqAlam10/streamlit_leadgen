from datetime import datetime
import os
import time
import streamlit as st
from fpdf import FPDF
import base64


def get_image_base64(path):
    with open(path, "rb") as image_file:
        return base64.b64encode(image_file.read()).decode('utf-8')


def generate_receipt(cart_items, total, amount_paid):
    print(f"DEBUG: Amount Paid Received = {amount_paid}")
    current_time = datetime.now().strftime("%Y-%m-%d %I:%M:%S %p")
    balance_to_return = max(amount_paid - total, 0)

    logo_path = os.path.join("static", "wall_master.jpg")
    logo_base64 = get_image_base64(logo_path) if os.path.exists(logo_path) else None

    receipt_html = f"""
    <html>
    <head>
    <style>
        body {{
            font-family: Arial, sans-serif;
            margin: 0;
            padding: 0;
            background-color: #f0f8ff;
            display: flex;
            justify-content: center;
            align-items: center;
            min-height: 100vh;
        }}
        .receipt {{
            background-color: #ffffff;
            padding: 25px;
            border-radius: 8px;
            width: 80mm;
            margin: 20px auto;
            box-shadow: 0 4px 8px rgba(0, 0, 0, 0.1);
            border-top: 5px solid #1e90ff;
        }}
        .logo {{ text-align: center; margin-bottom: 15px; }}
        .logo img {{ max-width: 120px; max-height: 80px; }}
        .receipt h1 {{ color: #1e90ff; font-size: 22px; margin: 10px 0; text-align: center; font-weight: bold; }}
        .receipt .store-info {{ text-align: center; margin-bottom: 15px; font-size: 12px; color: #555; }}
        .receipt .transaction-info {{ font-size: 12px; margin-bottom: 15px; color: #555; border-bottom: 1px dashed #ddd; padding-bottom: 10px; }}
        .receipt table {{ width: 100%; border-collapse: collapse; margin-bottom: 15px; }}
        .receipt table th {{ background-color: #e6f2ff; color: #1e90ff; padding: 6px; text-align: left; font-size: 12px; border-bottom: 1px solid #1e90ff; }}
        .receipt table td {{ padding: 6px; text-align: left; font-size: 12px; border-bottom: 1px solid #eee; }}
        .receipt .totals {{ margin-top: 15px; border-top: 1px dashed #ddd; padding-top: 10px; }}
        .receipt .total-row {{ display: flex; justify-content: space-between; margin: 5px 0; font-size: 13px; }}
        .receipt .total-label {{ font-weight: bold; color: #1e90ff; }}
        .receipt .total-value {{ font-weight: bold; }}
        .receipt .balance {{ color: #4CAF50; }}
        .receipt .footer {{ margin-top: 20px; text-align: center; font-size: 11px; color: #777; border-top: 1px dashed #ddd; padding-top: 10px; }}
    </style>
    </head>
    <body>
    <div class="receipt">
        <div class="logo">
            {"<img src='data:image/png;base64," + logo_base64 + "' alt='Store Logo'>" if logo_base64 else ""}
        </div>
        <h1>ALIF ERP</h1>
        <div class="store-info">
            <p>123 Main Street, City Center</p>
            <p>Phone: +92 300 1234567</p>
        </div>
        <div class="transaction-info">
            <p><strong>Date:</strong> {current_time}</p>
            <p><strong>Invoice #:</strong> {int(time.time())}</p>
        </div>
        <table>
            <thead>
                <tr>
                    <th>Item</th>
                    <th>Qty</th>
                    <th>Price</th>
                    <th>Total</th>
                </tr>
            </thead>
            <tbody>
    """

    for item in cart_items:
        receipt_html += f"""
            <tr>
                <td>{item["name"]}</td>
                <td>{item["quantity"]}</td>
                <td>Rs.{item["price"]:.2f}</td>
                <td>Rs.{item["price"] * item["quantity"]:.2f}</td>
            </tr>
        """

    receipt_html += f"""
            </tbody>
        </table>
        <div class="totals">
            <div class="total-row">
                <span class="total-label">Subtotal:</span>
                <span class="total-value">Rs.{total:.2f}</span>
            </div>
            <div class="total-row">
                <span class="total-label">Amount Paid:</span>
                <span class="total-value">Rs.{amount_paid:.2f}</span>
            </div>
            <div class="total-row">
                <span class="total-label">Balance:</span>
                <span class="total-value balance">Rs.{balance_to_return:.2f}</span>
            </div>
        </div>
        <div class="footer">
            <p>Thank you for shopping with us!</p>
            <p>Returns within 7 days with receipt</p>
        </div>
    </div>
    </body>
    </html>
    """

    return receipt_html


def save_receipt_as_pdf(html_content, cart_items=None, total=0, amount_paid=0):
    """Generate PDF receipt using fpdf (no external tools required)."""
    receipt_dir = "receipts"
    os.makedirs(receipt_dir, exist_ok=True)
    timestamp = int(time.time())
    pdf_path = os.path.join(receipt_dir, f"receipt_{timestamp}.pdf")

    try:
        pdf = FPDF()
        pdf.add_page()
        pdf.set_margins(10, 10, 10)

        # Header
        pdf.set_font("Arial", "B", 16)
        pdf.set_text_color(30, 144, 255)
        pdf.cell(0, 10, "ALIF ERP", ln=True, align="C")

        pdf.set_font("Arial", "", 9)
        pdf.set_text_color(85, 85, 85)
        pdf.cell(0, 5, "123 Main Street, City Center", ln=True, align="C")
        pdf.cell(0, 5, "Phone: +92 300 1234567", ln=True, align="C")
        pdf.ln(3)

        # Date / Invoice
        pdf.set_font("Arial", "", 9)
        pdf.cell(0, 5, f"Date: {datetime.now().strftime('%Y-%m-%d %I:%M %p')}", ln=True)
        pdf.cell(0, 5, f"Invoice #: {timestamp}", ln=True)
        pdf.ln(3)

        # Divider
        pdf.set_draw_color(200, 200, 200)
        pdf.line(10, pdf.get_y(), 200, pdf.get_y())
        pdf.ln(3)

        # Table header
        pdf.set_font("Arial", "B", 9)
        pdf.set_fill_color(230, 242, 255)
        pdf.set_text_color(30, 144, 255)
        pdf.cell(75, 7, "Item", border=1, fill=True)
        pdf.cell(25, 7, "Qty", border=1, fill=True, align="C")
        pdf.cell(40, 7, "Price", border=1, fill=True, align="R")
        pdf.cell(40, 7, "Total", border=1, fill=True, align="R")
        pdf.ln()

        # Table rows
        pdf.set_font("Arial", "", 9)
        pdf.set_text_color(0, 0, 0)
        items = cart_items or []
        for item in items:
            name = str(item.get("name", ""))[:30]
            qty = str(item.get("quantity", 1))
            price = float(item.get("price", 0))
            line_total = price * int(item.get("quantity", 1))
            pdf.cell(75, 6, name, border=1)
            pdf.cell(25, 6, qty, border=1, align="C")
            pdf.cell(40, 6, f"Rs.{price:.2f}", border=1, align="R")
            pdf.cell(40, 6, f"Rs.{line_total:.2f}", border=1, align="R")
            pdf.ln()

        pdf.ln(3)

        # Totals
        balance = max(float(amount_paid) - float(total), 0)
        pdf.set_font("Arial", "B", 10)
        pdf.set_text_color(30, 144, 255)
        pdf.cell(140, 7, "Subtotal:", align="R")
        pdf.set_text_color(0, 0, 0)
        pdf.cell(40, 7, f"Rs.{float(total):.2f}", align="R", ln=True)

        pdf.set_text_color(30, 144, 255)
        pdf.cell(140, 7, "Amount Paid:", align="R")
        pdf.set_text_color(0, 0, 0)
        pdf.cell(40, 7, f"Rs.{float(amount_paid):.2f}", align="R", ln=True)

        pdf.set_text_color(30, 144, 255)
        pdf.cell(140, 7, "Balance:", align="R")
        pdf.set_text_color(76, 175, 80)
        pdf.cell(40, 7, f"Rs.{balance:.2f}", align="R", ln=True)

        pdf.ln(4)
        pdf.line(10, pdf.get_y(), 200, pdf.get_y())
        pdf.ln(3)

        # Footer
        pdf.set_font("Arial", "I", 8)
        pdf.set_text_color(119, 119, 119)
        pdf.cell(0, 5, "Thank you for shopping with us!", ln=True, align="C")
        pdf.cell(0, 5, "Returns within 7 days with receipt", ln=True, align="C")

        pdf.output(pdf_path)
        print(f"PDF saved to: {pdf_path}")
        return pdf_path

    except Exception as e:
        print(f"Error saving PDF: {e}")
        # Fallback to HTML
        html_path = os.path.join(receipt_dir, f"receipt_{timestamp}.html")
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(html_content)
        print(f"Fallback HTML saved to: {html_path}")
        return html_path


def show_receipt(html_content, cart_items=None, total=0, amount_paid=0):
    """Generate PDF download button and show HTML preview."""
    receipt_dir = "receipts"
    os.makedirs(receipt_dir, exist_ok=True)

    pdf_path = save_receipt_as_pdf(html_content, cart_items=cart_items, total=total, amount_paid=amount_paid)

    if pdf_path:
        file_ext = os.path.splitext(pdf_path)[1].lower()
        mime_type = "application/pdf" if file_ext == ".pdf" else "text/html"
        file_name = f"Receipt_{int(time.time())}{file_ext}"

        with open(pdf_path, "rb") as f:
            st.download_button(
                "📥 Download Receipt",
                f,
                file_name=file_name,
                mime=mime_type,
            )
        st.success("Receipt generated successfully!")
        os.remove(pdf_path)

    st.markdown("### Receipt Preview")
    st.html(html_content)
