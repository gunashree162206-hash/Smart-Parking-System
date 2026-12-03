
import os
import sqlite3
from werkzeug.security import generate_password_hash

DATABASE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "parking.db"
)


def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_db()
    cursor = conn.cursor()

    # Users table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user'
        )
    """)

    # Parking slots table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS parking_slots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slot_number TEXT UNIQUE NOT NULL,
            status TEXT NOT NULL DEFAULT 'Available',
            vehicle_type TEXT NOT NULL DEFAULT 'Legacy'
        )
    """)

    # Add vehicle_type to an existing parking_slots table
    columns = [
        row["name"]
        for row in cursor.execute(
            "PRAGMA table_info(parking_slots)"
        ).fetchall()
    ]

    if "vehicle_type" not in columns:
        cursor.execute("""
            ALTER TABLE parking_slots
            ADD COLUMN vehicle_type TEXT NOT NULL DEFAULT 'Legacy'
        """)

    # Parking history table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS parking_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            vehicle_number TEXT NOT NULL,
            slot_number TEXT NOT NULL,
            entry_time TEXT NOT NULL,
            exit_time TEXT,
            fee REAL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'Parked',
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    """)

    # Default admin account
    admin = cursor.execute(
        "SELECT id FROM users WHERE email = ?",
        ("admin@gmail.com",)
    ).fetchone()

    if not admin:
        cursor.execute("""
            INSERT INTO users (name, email, password, role)
            VALUES (?, ?, ?, ?)
        """, (
            "Administrator",
            "admin@gmail.com",
            generate_password_hash("admin123"),
            "admin"
        ))

    # Create 10 car parking slots
    for i in range(1, 11):
        cursor.execute("""
            INSERT OR IGNORE INTO parking_slots
            (slot_number, status, vehicle_type)
            VALUES (?, 'Available', 'Car')
        """, (f"CAR{i:02d}",))

    # Create 10 bike parking slots
    for i in range(1, 11):
        cursor.execute("""
            INSERT OR IGNORE INTO parking_slots
            (slot_number, status, vehicle_type)
            VALUES (?, 'Available', 'Bike')
        """, (f"BIKE{i:02d}",))

    # Create 10 bicycle parking slots
    for i in range(1, 11):
        cursor.execute("""
            INSERT OR IGNORE INTO parking_slots
            (slot_number, status, vehicle_type)
            VALUES (?, 'Available', 'Bicycle')
        """, (f"CYCLE{i:02d}",))

    conn.commit()
    conn.close()


if __name__ == "__main__":
    init_db()
    print("Smart Parking Database Created Successfully!")
