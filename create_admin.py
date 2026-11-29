
from database import create_tables, get_connection
from werkzeug.security import generate_password_hash
from getpass import getpass
import sqlite3

create_tables()

print("=== Create Administrator Account ===")

name = input("Enter administrator name: ").strip()
email = input("Enter administrator email: ").strip().lower()
password = getpass("Enter administrator password: ")
confirm_password = getpass("Confirm password: ")

if not name or not email or not password:
    print("All fields are required.")

elif len(password) < 8:
    print("Password must contain at least 8 characters.")

elif password != confirm_password:
    print("Passwords do not match.")

else:
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            INSERT INTO users (name, email, password_hash, role)
            VALUES (?, ?, ?, 'admin')
        """, (
            name,
            email,
            generate_password_hash(password)
        ))

        conn.commit()
        print("Administrator account created successfully!")

    except sqlite3.IntegrityError:
        print("An account with this email already exists.")

    finally:
        conn.close()
