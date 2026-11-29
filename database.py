
import os
import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")


def get_connection():
    if not DATABASE_URL:
        raise ValueError(
            "DATABASE_URL is missing. Check your .env file."
        )

    conn = psycopg.connect(
        DATABASE_URL,
        row_factory=dict_row
    )

    return conn


def create_tables():
    conn = get_connection()

    try:
        with conn.cursor() as cursor:

            # Users table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id BIGSERIAL PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'user'
                        CHECK (role IN ('user', 'admin')),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Franchises table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS franchises (
                    id BIGSERIAL PRIMARY KEY,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    investment TEXT NOT NULL,
                    location TEXT NOT NULL,
                    description TEXT NOT NULL
                )
            """)

            # Applications table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS applications (
                    id BIGSERIAL PRIMARY KEY,
                    applicant_name TEXT NOT NULL,
                    email TEXT NOT NULL,
                    phone TEXT NOT NULL,
                    franchise_id BIGINT NOT NULL
                        REFERENCES franchises(id),
                    message TEXT,
                    document_filename TEXT,
                    status TEXT DEFAULT 'Pending',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    user_id BIGINT REFERENCES users(id)
                )
            """)

        conn.commit()
        print("PostgreSQL database and tables created successfully!")

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    create_tables()
