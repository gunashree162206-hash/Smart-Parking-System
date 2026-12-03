
import os
import math
import sqlite3
from datetime import datetime
from functools import wraps

import razorpay

from flask import (
    Flask, render_template, request,
    redirect, url_for, session, flash
)

from werkzeug.security import generate_password_hash, check_password_hash
from database import get_db, init_db


app = Flask(__name__)
app.secret_key = os.environ.get(
    "FLASK_SECRET_KEY",
    "smart-parking-secret-key-change-later"
)

# Razorpay Test Mode keys
RAZORPAY_KEY_ID = os.environ.get("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = os.environ.get("RAZORPAY_KEY_SECRET", "")

razorpay_client = None

if RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET:
    razorpay_client = razorpay.Client(
        auth=(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET)
    )


# ---------------- DATABASE UPDATES ----------------

def update_database():

    conn = get_db()

    user_columns = [
        row["name"]
        for row in conn.execute("PRAGMA table_info(users)").fetchall()
    ]

    if "phone" not in user_columns:
        conn.execute(
            "ALTER TABLE users ADD COLUMN phone TEXT DEFAULT ''"
        )

    history_columns = [
        row["name"]
        for row in conn.execute(
            "PRAGMA table_info(parking_history)"
        ).fetchall()
    ]

    if "vehicle_type" not in history_columns:
        conn.execute("""
            ALTER TABLE parking_history
            ADD COLUMN vehicle_type TEXT NOT NULL DEFAULT 'Car'
        """)

    if "fee" not in history_columns:
        conn.execute("""
            ALTER TABLE parking_history
            ADD COLUMN fee REAL DEFAULT 0
        """)

    if "exit_time" not in history_columns:
        conn.execute("""
            ALTER TABLE parking_history
            ADD COLUMN exit_time TEXT
        """)

    if "payment_status" not in history_columns:
        conn.execute("""
            ALTER TABLE parking_history
            ADD COLUMN payment_status TEXT DEFAULT 'Unpaid'
        """)

    if "razorpay_order_id" not in history_columns:
        conn.execute("""
            ALTER TABLE parking_history
            ADD COLUMN razorpay_order_id TEXT
        """)

    if "razorpay_payment_id" not in history_columns:
        conn.execute("""
            ALTER TABLE parking_history
            ADD COLUMN razorpay_payment_id TEXT
        """)

    conn.commit()
    conn.close()


# ---------------- PARKING FEE CALCULATION ----------------

def calculate_parking_fee(entry_time_text):

    entry_time = datetime.strptime(
        entry_time_text,
        "%Y-%m-%d %H:%M:%S"
    )

    exit_time = datetime.now()

    hours = max(
        1,
        math.ceil(
            (exit_time - entry_time).total_seconds() / 3600
        )
    )

    fee = 20 + max(0, hours - 1) * 10

    return hours, fee, exit_time


# ---------------- LOGIN PROTECTION ----------------

def login_required(function):

    @wraps(function)
    def wrapper(*args, **kwargs):

        if "user_id" not in session:
            flash("Please login first.", "warning")
            return redirect(url_for("login"))

        return function(*args, **kwargs)

    return wrapper


def admin_required(function):

    @wraps(function)
    @login_required
    def wrapper(*args, **kwargs):

        if session.get("role") != "admin":
            flash("Admin access required.", "danger")
            return redirect(url_for("user_dashboard"))

        return function(*args, **kwargs)

    return wrapper


# ---------------- HOME PAGE ----------------

@app.route("/")
def home():

    conn = get_db()

    total_slots = conn.execute("""
        SELECT COUNT(*)
        FROM parking_slots
        WHERE vehicle_type != 'Legacy'
    """).fetchone()[0]

    available_slots = conn.execute("""
        SELECT COUNT(*)
        FROM parking_slots
        WHERE status = 'Available'
        AND vehicle_type != 'Legacy'
    """).fetchone()[0]

    conn.close()

    return render_template(
        "index.html",
        total_slots=total_slots,
        available_slots=available_slots
    )


# ---------------- REGISTER ----------------

@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        phone = request.form.get("phone", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not name or not phone or not email or not password:
            flash("Please fill all required fields.", "danger")
            return redirect(url_for("register"))

        if not phone.isdigit() or len(phone) != 10:
            flash("Enter a valid 10-digit phone number.", "danger")
            return redirect(url_for("register"))

        if len(password) < 6:
            flash("Password must contain at least 6 characters.", "danger")
            return redirect(url_for("register"))

        if password != confirm_password:
            flash("Passwords do not match.", "danger")
            return redirect(url_for("register"))

        conn = get_db()

        try:
            conn.execute("""
                INSERT INTO users
                (name, phone, email, password, role)
                VALUES (?, ?, ?, ?, 'user')
            """, (
                name,
                phone,
                email,
                generate_password_hash(password)
            ))

            conn.commit()
            flash("Registration successful! Please login.", "success")
            return redirect(url_for("login"))

        except sqlite3.IntegrityError:
            flash("Email already registered. Try another email.", "danger")

        finally:
            conn.close()

    return render_template("register.html")


# ---------------- LOGIN ----------------

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        conn = get_db()

        user = conn.execute("""
            SELECT *
            FROM users
            WHERE email = ?
        """, (email,)).fetchone()

        conn.close()

        if user and check_password_hash(user["password"], password):

            session.clear()

            session["user_id"] = user["id"]
            session["name"] = user["name"]
            session["role"] = user["role"]

            flash("Welcome back!", "success")

            if user["role"] == "admin":
                return redirect(url_for("admin_dashboard"))

            return redirect(url_for("user_dashboard"))

        flash("Invalid email or password.", "danger")

    return render_template("login.html")


# ---------------- LOGOUT ----------------

@app.route("/logout")
def logout():

    session.clear()

    flash("You have logged out successfully.", "success")

    return redirect(url_for("home"))


# ---------------- USER DASHBOARD ----------------

@app.route("/user-dashboard")
@login_required
def user_dashboard():

    if session.get("role") == "admin":
        return redirect(url_for("admin_dashboard"))

    conn = get_db()
    user_id = session["user_id"]

    total_slots = conn.execute("""
        SELECT COUNT(*)
        FROM parking_slots
        WHERE vehicle_type != 'Legacy'
    """).fetchone()[0]

    available_slots = conn.execute("""
        SELECT COUNT(*)
        FROM parking_slots
        WHERE status = 'Available'
        AND vehicle_type != 'Legacy'
    """).fetchone()[0]

    vehicles = conn.execute("""
        SELECT COUNT(DISTINCT vehicle_number)
        FROM parking_history
        WHERE user_id = ?
    """, (user_id,)).fetchone()[0]

    total_spent = conn.execute("""
        SELECT COALESCE(SUM(fee), 0)
        FROM parking_history
        WHERE user_id = ?
        AND payment_status = 'Paid'
    """, (user_id,)).fetchone()[0]

    active = conn.execute("""
        SELECT *
        FROM parking_history
        WHERE user_id = ?
        AND status = 'Parked'
        ORDER BY id DESC
    """, (user_id,)).fetchall()

    slots = conn.execute("""
        SELECT *
        FROM parking_slots
        WHERE vehicle_type != 'Legacy'
        ORDER BY slot_number
    """).fetchall()

    recent = conn.execute("""
        SELECT *
        FROM parking_history
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT 5
    """, (user_id,)).fetchall()

    my_vehicles = conn.execute("""
        SELECT *
        FROM parking_history
        WHERE user_id = ?
        ORDER BY id DESC
    """, (user_id,)).fetchall()

    conn.close()

    return render_template(
        "user_dashboard.html",
        total_slots=total_slots,
        available_slots=available_slots,
        vehicles=vehicles,
        total_spent=total_spent,
        active=active,
        slots=slots,
        recent=recent,
        my_vehicles=my_vehicles
    )


# ---------------- PARKING ENTRY ----------------

@app.route("/entry", methods=["GET", "POST"])
@login_required
def entry():

    if session.get("role") == "admin":
        return redirect(url_for("admin_dashboard"))

    if request.method == "POST":

        vehicle = request.form.get(
            "vehicle_number", ""
        ).strip().upper()

        vehicle_type = request.form.get(
            "vehicle_type", ""
        ).strip().title()

        slot_number = request.form.get(
            "slot_number", ""
        ).strip().upper()

        allowed_types = ["Car", "Bike", "Bicycle"]

        if not vehicle or not slot_number or vehicle_type not in allowed_types:
            flash("Please enter all vehicle details.", "danger")
            return redirect(url_for("entry"))

        conn = get_db()

        already_parked = conn.execute("""
            SELECT id
            FROM parking_history
            WHERE UPPER(vehicle_number) = ?
            AND status = 'Parked'
        """, (vehicle,)).fetchone()

        slot = conn.execute("""
            SELECT *
            FROM parking_slots
            WHERE slot_number = ?
            AND vehicle_type = ?
            AND status = 'Available'
        """, (slot_number, vehicle_type)).fetchone()

        if already_parked:

            flash("This vehicle is already parked.", "danger")

        elif not slot:

            flash("Please select an available slot for your vehicle type.", "danger")

        else:

            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            conn.execute("""
                INSERT INTO parking_history
                (
                    user_id,
                    vehicle_number,
                    vehicle_type,
                    slot_number,
                    entry_time,
                    status,
                    fee,
                    payment_status
                )
                VALUES (?, ?, ?, ?, ?, 'Parked', 0, 'Unpaid')
            """, (
                session["user_id"],
                vehicle,
                vehicle_type,
                slot_number,
                now
            ))

            conn.execute("""
                UPDATE parking_slots
                SET status = 'Occupied'
                WHERE slot_number = ?
                AND vehicle_type = ?
            """, (slot_number, vehicle_type))

            conn.commit()

            flash("Vehicle entry recorded successfully!", "success")

        conn.close()

        return redirect(url_for("entry"))

    conn = get_db()

    slots = conn.execute("""
        SELECT *
        FROM parking_slots
        WHERE status = 'Available'
        AND vehicle_type IN ('Car', 'Bike', 'Bicycle')
        ORDER BY slot_number
    """).fetchall()

    conn.close()

    return render_template("entry.html", slots=slots)


# ---------------- VEHICLE EXIT ----------------

@app.route("/exit", methods=["GET", "POST"])
@login_required
def exit_vehicle():

    if request.method == "POST":
        flash("Please select Pay Online to complete your vehicle exit.", "info")
        return redirect(url_for("exit_vehicle"))

    conn = get_db()

    if session.get("role") == "admin":

        active = conn.execute("""
            SELECT parking_history.*, users.name AS owner_name,
                   users.phone AS owner_phone
            FROM parking_history
            LEFT JOIN users
            ON parking_history.user_id = users.id
            WHERE LOWER(TRIM(parking_history.status)) = 'parked'
            ORDER BY parking_history.id DESC
        """).fetchall()

    else:

        active = conn.execute("""
            SELECT *
            FROM parking_history
            WHERE user_id = ?
            AND LOWER(TRIM(status)) = 'parked'
            ORDER BY id DESC
        """, (session["user_id"],)).fetchall()

    conn.close()

    return render_template(
        "exit.html",
        active=active
    )


# ---------------- CREATE RAZORPAY PAYMENT ----------------

@app.route("/create-payment/<int:record_id>", methods=["POST"])
@login_required
def create_payment(record_id):

    if razorpay_client is None:
        flash(
            "Razorpay Test API keys are not configured. Configure your keys first.",
            "danger"
        )
        return redirect(url_for("exit_vehicle"))

    conn = get_db()

    if session.get("role") == "admin":

        record = conn.execute("""
            SELECT *
            FROM parking_history
            WHERE id = ?
            AND status = 'Parked'
        """, (record_id,)).fetchone()

    else:

        record = conn.execute("""
            SELECT *
            FROM parking_history
            WHERE id = ?
            AND user_id = ?
            AND status = 'Parked'
        """, (record_id, session["user_id"])).fetchone()

    if not record:
        conn.close()
        flash("Active parking record not found.", "danger")
        return redirect(url_for("exit_vehicle"))

    if record["payment_status"] == "Paid":
        conn.close()
        flash("This parking record is already paid.", "info")
        return redirect(url_for("exit_vehicle"))

    hours, fee, exit_time = calculate_parking_fee(record["entry_time"])

    amount_paise = int(round(fee * 100))

    try:

        order = razorpay_client.order.create(data={
            "amount": amount_paise,
            "currency": "INR",
            "receipt": f"parking_{record_id}"
        })

        conn.execute("""
            UPDATE parking_history
            SET fee = ?,
                payment_status = 'Pending',
                razorpay_order_id = ?
            WHERE id = ?
        """, (
            fee,
            order["id"],
            record_id
        ))

        conn.commit()
        conn.close()

        return render_template(
            "payment.html",
            order=order,
            record=record,
            amount=fee,
            key_id=RAZORPAY_KEY_ID
        )

    except Exception as error:

        conn.close()
        print("Razorpay order error:", error)

        flash("Unable to create payment. Please try again.", "danger")
        return redirect(url_for("exit_vehicle"))


# ---------------- VERIFY RAZORPAY PAYMENT ----------------

@app.route("/payment-success", methods=["POST"])
@login_required
def payment_success():

    payment_id = request.form.get("razorpay_payment_id", "")
    order_id = request.form.get("razorpay_order_id", "")
    signature = request.form.get("razorpay_signature", "")
    record_id = request.form.get("record_id", type=int)

    if not all([payment_id, order_id, signature, record_id]):
        flash("Payment details are incomplete.", "danger")
        return redirect(url_for("exit_vehicle"))

    if razorpay_client is None:
        flash("Payment service is not configured.", "danger")
        return redirect(url_for("exit_vehicle"))

    conn = get_db()

    if session.get("role") == "admin":

        record = conn.execute("""
            SELECT *
            FROM parking_history
            WHERE id = ?
            AND razorpay_order_id = ?
        """, (record_id, order_id)).fetchone()

    else:

        record = conn.execute("""
            SELECT *
            FROM parking_history
            WHERE id = ?
            AND user_id = ?
            AND razorpay_order_id = ?
        """, (
            record_id,
            session["user_id"],
            order_id
        )).fetchone()

    if not record:
        conn.close()
        flash("Payment does not match your parking record.", "danger")
        return redirect(url_for("exit_vehicle"))

    if record["status"] != "Parked":
        conn.close()
        flash("This parking record is already completed.", "info")
        return redirect(url_for("history"))

    try:

        razorpay_client.utility.verify_payment_signature({
            "razorpay_order_id": order_id,
            "razorpay_payment_id": payment_id,
            "razorpay_signature": signature
        })

        payment = razorpay_client.payment.fetch(payment_id)

        expected_amount = int(round(float(record["fee"]) * 100))

        if payment.get("order_id") != order_id:
            raise ValueError("Incorrect payment order.")

        if int(payment.get("amount", 0)) != expected_amount:
            raise ValueError("Incorrect payment amount.")

        if payment.get("currency") != "INR":
            raise ValueError("Incorrect payment currency.")

        # Capture the payment if it is authorized but not yet captured.
        if payment.get("status") == "authorized":
            razorpay_client.payment.capture(payment_id, expected_amount)
            payment = razorpay_client.payment.fetch(payment_id)

        if payment.get("status") != "captured":
            raise ValueError("Payment has not been captured.")

        exit_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        conn.execute("""
            UPDATE parking_history
            SET exit_time = ?,
                status = 'Completed',
                payment_status = 'Paid',
                razorpay_payment_id = ?
            WHERE id = ?
            AND razorpay_order_id = ?
            AND status = 'Parked'
        """, (
            exit_time,
            payment_id,
            record_id,
            order_id
        ))

        conn.execute("""
            UPDATE parking_slots
            SET status = 'Available'
            WHERE slot_number = ?
        """, (record["slot_number"],))

        conn.commit()
        conn.close()

        flash("Payment successful! Vehicle exit completed.", "success")
        return redirect(url_for("history"))

    except Exception as error:

        conn.close()
        print("Payment verification error:", error)

        flash(
            "Payment could not be verified. Your parking record remains active. Please contact support if money was deducted.",
            "danger"
        )

        return redirect(url_for("exit_vehicle"))


# ---------------- PARKING HISTORY ----------------

@app.route("/history")
@login_required
def history():

    conn = get_db()

    if session.get("role") == "admin":

        records = conn.execute("""
            SELECT parking_history.*, users.name,
                   users.phone, users.email
            FROM parking_history
            LEFT JOIN users
            ON parking_history.user_id = users.id
            ORDER BY parking_history.id DESC
        """).fetchall()

    else:

        records = conn.execute("""
            SELECT *
            FROM parking_history
            WHERE user_id = ?
            ORDER BY id DESC
        """, (session["user_id"],)).fetchall()

    conn.close()

    return render_template(
        "history.html",
        records=records,
        history=records
    )


# ---------------- ADMIN DASHBOARD ----------------

@app.route("/admin-dashboard")
@admin_required
def admin_dashboard():

    conn = get_db()

    total_slots = conn.execute("""
        SELECT COUNT(*)
        FROM parking_slots
        WHERE vehicle_type != 'Legacy'
    """).fetchone()[0]

    available_slots = conn.execute("""
        SELECT COUNT(*)
        FROM parking_slots
        WHERE status = 'Available'
        AND vehicle_type != 'Legacy'
    """).fetchone()[0]

    occupied_slots = conn.execute("""
        SELECT COUNT(*)
        FROM parking_slots
        WHERE status = 'Occupied'
        AND vehicle_type != 'Legacy'
    """).fetchone()[0]

    total_users = conn.execute("""
        SELECT COUNT(*)
        FROM users
        WHERE role = 'user'
    """).fetchone()[0]

    total_vehicles = conn.execute("""
        SELECT COUNT(DISTINCT vehicle_number)
        FROM parking_history
    """).fetchone()[0]

    total_revenue = conn.execute("""
        SELECT COALESCE(SUM(fee), 0)
        FROM parking_history
        WHERE payment_status = 'Paid'
    """).fetchone()[0]

    records = conn.execute("""
        SELECT parking_history.*,
               users.name AS owner_name,
               users.phone AS owner_phone,
               users.email AS owner_email
        FROM parking_history
        LEFT JOIN users
        ON parking_history.user_id = users.id
        ORDER BY parking_history.id DESC
    """).fetchall()

    users = conn.execute("""
        SELECT id, name, phone, email
        FROM users
        WHERE role = 'user'
        ORDER BY id DESC
    """).fetchall()

    active = conn.execute("""
        SELECT *
        FROM parking_history
        WHERE status = 'Parked'
        ORDER BY id DESC
    """).fetchall()

    slots = conn.execute("""
        SELECT *
        FROM parking_slots
        WHERE vehicle_type != 'Legacy'
        ORDER BY slot_number
    """).fetchall()

    conn.close()

    return render_template(
        "admin_dashboard.html",
        total_slots=total_slots,
        available_slots=available_slots,
        occupied_slots=occupied_slots,
        total_users=total_users,
        total_vehicles=total_vehicles,
        total_revenue=total_revenue,
        records=records,
        users=users,
        active=active,
        slots=slots
    )


# ---------------- START APPLICATION ----------------

if __name__ == "__main__":

    init_db()
    update_database()

    print("Smart Parking Management System Started!")
    print("Open http://127.0.0.1:5000 in your browser")

    app.run(debug=True)
