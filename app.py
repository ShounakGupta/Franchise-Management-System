
import os
import uuid
import psycopg
import requests
from dotenv import load_dotenv

from functools import wraps
from flask import Flask, render_template, request, redirect, session, url_for
from database import create_tables, get_connection
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
load_dotenv()
app = Flask(__name__)

app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY")

if not app.config["SECRET_KEY"]:
    raise RuntimeError("SECRET_KEY environment variable is not set.")

app.config["UPLOAD_FOLDER"] = "uploads"
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg"}

SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_SERVICE_ROLE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")

STORAGE_BUCKET = "application-documents"
def upload_to_supabase(file, filename):
    if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
        raise RuntimeError("Supabase Storage credentials are missing.")

    url = f"{SUPABASE_URL}/storage/v1/object/{STORAGE_BUCKET}/{filename}"

    headers = {
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Content-Type": file.mimetype or "application/octet-stream",
        "x-upsert": "false"
    }

    response = requests.post(
        url,
        headers=headers,
        data=file.read(),
        timeout=30
    )

    response.raise_for_status()
    return filename

def get_supabase_signed_url(filename):
    url = (
        f"{SUPABASE_URL}/storage/v1/object/sign/"
        f"{STORAGE_BUCKET}/{filename}"
    )

    headers = {
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Content-Type": "application/json"
    }

    response = requests.post(
        url,
        headers=headers,
        json={"expiresIn": 300},
        timeout=30
    )

    response.raise_for_status()

    signed_url = response.json()["signedURL"]

    if signed_url.startswith("/"):
        signed_url = f"{SUPABASE_URL}/storage/v1{signed_url}"

    return signed_url

# Create PostgreSQL tables
create_tables()


# ADMIN LOGIN PROTECTION
def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):

        if "user_id" not in session:
            return redirect(url_for("login"))

        if session.get("role") != "admin":
            return redirect(url_for("home"))

        return f(*args, **kwargs)

    return decorated_function


# USER LOGIN PROTECTION
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):

        if "user_id" not in session:
            return redirect(url_for("login"))

        return f(*args, **kwargs)

    return decorated_function


# ADD SAMPLE FRANCHISES
def add_sample_franchises():
    conn = get_connection()

    try:
        with conn.cursor() as cursor:

            cursor.execute("SELECT COUNT(*) AS total FROM franchises")
            count = cursor.fetchone()["total"]

            if count == 0:
                sample_data = [
                    (
                        "Fresh Bites", "Food", "₹5-10 Lakhs",
                        "Kolkata",
                        "A quick-service food franchise offering snacks and beverages."
                    ),
                    (
                        "Style Studio", "Fashion", "₹8-15 Lakhs",
                        "Delhi",
                        "A clothing and lifestyle retail franchise."
                    ),
                    (
                        "Tech Point", "Technology", "₹10-20 Lakhs",
                        "Mumbai",
                        "A technology retail and accessories franchise."
                    ),
                    (
                        "Daily Mart", "Retail", "₹6-12 Lakhs",
                        "Kolkata",
                        "A neighbourhood convenience store franchise."
                    ),
                    (
                        "Fit Zone", "Fitness", "₹12-25 Lakhs",
                        "Bengaluru",
                        "A fitness centre franchise with modern equipment."
                    )
                ]

                cursor.executemany("""
                    INSERT INTO franchises
                    (name, category, investment, location, description)
                    VALUES (%s, %s, %s, %s, %s)
                """, sample_data)

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


add_sample_franchises()


# HOME PAGE
@app.route("/")
def home():
    return render_template("index.html")


# FRANCHISE LIST AND SEARCH
@app.route("/franchises")
def franchises():
    search = request.args.get("search", "").strip()

    conn = get_connection()

    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT * FROM franchises
                WHERE name ILIKE %s
                OR category ILIKE %s
                OR location ILIKE %s
                ORDER BY id DESC
            """, (
                f"%{search}%",
                f"%{search}%",
                f"%{search}%"
            ))

            franchise_list = cursor.fetchall()

    finally:
        conn.close()

    return render_template(
        "franchises.html",
        franchises=franchise_list,
        search=search
    )


# FRANCHISE APPLICATION
@app.route("/apply", methods=["GET", "POST"])
@login_required
def apply():
    conn = get_connection()

    success = False
    error = None
    application_id = None

    try:
        with conn.cursor() as cursor:

            if request.method == "POST":
                applicant_name = request.form["applicant_name"]
                email = request.form["email"]
                phone = request.form["phone"]
                franchise_id = request.form["franchise_id"]
                message = request.form["message"]

                uploaded_file = request.files.get("document")
                document_filename = None

                if uploaded_file and uploaded_file.filename:
                    original_name = secure_filename(
                        uploaded_file.filename
                    )

                    extension = original_name.rsplit(".", 1)[-1].lower()

                    if "." not in original_name or extension not in ALLOWED_EXTENSIONS:
                        error = "Only PDF, PNG, JPG and JPEG files are allowed."

                    else:
                        document_filename = (
                            uuid.uuid4().hex + "." + extension
                        )

                        try:
                            upload_to_supabase(uploaded_file, document_filename)

                        except requests.RequestException:
                            document_filename = None
                            error = "Document upload failed. Please try again."

                if not error:
                    cursor.execute("""
                        INSERT INTO applications
                        (
                            applicant_name,
                            email,
                            phone,
                            franchise_id,
                            message,
                            document_filename,
                            user_id
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        RETURNING id
                    """, (
                        applicant_name,
                        email,
                        phone,
                        franchise_id,
                        message,
                        document_filename,
                        session["user_id"]
                    ))

                    application_id = cursor.fetchone()["id"]

                    conn.commit()
                    success = True

            cursor.execute("""
                SELECT id, name
                FROM franchises
                ORDER BY name
            """)

            franchise_list = cursor.fetchall()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    return render_template(
        "apply.html",
        franchises=franchise_list,
        success=success,
        error=error,
        application_id=application_id
    )

# VIEW APPLICATION DOCUMENT
@app.route("/application/document/<int:application_id>")
@login_required
def application_document(application_id):

    conn = get_connection()

    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT document_filename, user_id
                FROM applications
                WHERE id = %s
            """, (application_id,))

            application = cursor.fetchone()

        if not application:
            return "Application not found.", 404

        if session.get("role") != "admin":
            if application["user_id"] != session["user_id"]:
                return "Access denied.", 403

        if not application["document_filename"]:
            return "No document uploaded.", 404

        signed_url = get_supabase_signed_url(
            application["document_filename"]
        )

        return redirect(signed_url)

    finally:
        conn.close()
# USER DASHBOARD
@app.route("/dashboard")
@login_required
def dashboard():

    conn = get_connection()

    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT applications.*,
                       franchises.name AS franchise_name
                FROM applications
                JOIN franchises
                ON applications.franchise_id = franchises.id
                WHERE applications.user_id = %s
                ORDER BY applications.id DESC
            """, (session["user_id"],))

            applications = cursor.fetchall()

    finally:
        conn.close()

    return render_template(
        "dashboard.html",
        applications=applications
    )


# APPLICATION STATUS TRACKING
@app.route("/track", methods=["GET", "POST"])
@login_required
def track():
    application = None
    error = None

    if request.method == "POST":
        application_id = request.form.get("application_id")

        conn = get_connection()

        try:
            with conn.cursor() as cursor:
                cursor.execute("""
                    SELECT applications.*,
                           franchises.name AS franchise_name
                    FROM applications
                    JOIN franchises
                    ON applications.franchise_id = franchises.id
                    WHERE applications.id = %s
                    AND applications.user_id = %s
                """, (
                    application_id,
                    session["user_id"]
                ))

                application = cursor.fetchone()

        finally:
            conn.close()

        if application is None:
            error = "No application found with this ID."

    return render_template(
        "track.html",
        application=application,
        error=error
    )


# ADMIN DASHBOARD
@app.route("/admin")
@admin_required
def admin():

    conn = get_connection()

    try:
        with conn.cursor() as cursor:

            # Get all applications
            cursor.execute("""
                SELECT applications.*,
                       franchises.name AS franchise_name
                FROM applications
                JOIN franchises
                ON applications.franchise_id = franchises.id
                ORDER BY applications.id DESC
            """)

            applications = cursor.fetchall()

            # Get all franchises
            cursor.execute("""
                SELECT *
                FROM franchises
                ORDER BY id DESC
            """)

            franchises = cursor.fetchall()

            # Dashboard statistics
            total_applications = len(applications)
            total_franchises = len(franchises)

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM applications
                WHERE status = 'Pending'
            """)

            pending_applications = cursor.fetchone()["total"]

    finally:
        conn.close()

    return render_template(
        "admin.html",
        applications=applications,
        franchises=franchises,
        total_applications=total_applications,
        total_franchises=total_franchises,
        pending_applications=pending_applications
    )


# UPDATE APPLICATION STATUS
@app.route(
    "/admin/update_status/<int:application_id>",
    methods=["POST"]
)
@admin_required
def update_status(application_id):

    new_status = request.form.get("status")

    allowed_statuses = ["Pending", "Approved", "Rejected"]

    if new_status not in allowed_statuses:
        return "Invalid application status", 400

    conn = get_connection()

    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                UPDATE applications
                SET status = %s
                WHERE id = %s
            """, (new_status, application_id))

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    return redirect("/admin")


# ADD FRANCHISE
@app.route("/admin/add_franchise", methods=["POST"])
@admin_required
def add_franchise():

    name = request.form.get("name")
    category = request.form.get("category")
    investment = request.form.get("investment")
    location = request.form.get("location")
    description = request.form.get("description")

    if not all([name, category, investment, location, description]):
        return "Please fill in all franchise details.", 400

    conn = get_connection()

    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                INSERT INTO franchises
                (name, category, investment, location, description)
                VALUES (%s, %s, %s, %s, %s)
            """, (
                name,
                category,
                investment,
                location,
                description
            ))

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    return redirect("/admin")


# EDIT FRANCHISE
@app.route(
    "/admin/edit_franchise/<int:franchise_id>",
    methods=["POST"]
)
@admin_required
def edit_franchise(franchise_id):

    name = request.form.get("name")
    category = request.form.get("category")
    investment = request.form.get("investment")
    location = request.form.get("location")
    description = request.form.get("description")

    if not all([name, category, investment, location, description]):
        return "Please fill in all franchise details.", 400

    conn = get_connection()

    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                UPDATE franchises
                SET name = %s,
                    category = %s,
                    investment = %s,
                    location = %s,
                    description = %s
                WHERE id = %s
            """, (
                name,
                category,
                investment,
                location,
                description,
                franchise_id
            ))

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    return redirect("/admin")


# DELETE FRANCHISE
@app.route(
    "/admin/delete_franchise/<int:franchise_id>",
    methods=["POST"]
)
@admin_required
def delete_franchise(franchise_id):

    conn = get_connection()

    try:
        with conn.cursor() as cursor:

            # Check associated applications
            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM applications
                WHERE franchise_id = %s
            """, (franchise_id,))

            application_count = cursor.fetchone()["total"]

            if application_count > 0:
                return (
                    "Cannot delete this franchise because "
                    "applications are associated with it."
                )

            cursor.execute("""
                DELETE FROM franchises
                WHERE id = %s
            """, (franchise_id,))

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    return redirect("/admin")


# USER REGISTRATION
@app.route("/register", methods=["GET", "POST"])
def register():

    error = None

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not name or not email or not password:
            error = "Please fill in all required fields."

        elif password != confirm_password:
            error = "Passwords do not match."

        elif len(password) < 8:
            error = "Password must contain at least 8 characters."

        else:
            password_hash = generate_password_hash(password)

            conn = get_connection()

            try:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        INSERT INTO users
                        (name, email, password_hash)
                        VALUES (%s, %s, %s)
                    """, (
                        name,
                        email,
                        password_hash
                    ))

                conn.commit()

                return redirect(url_for("login"))

            except psycopg.errors.UniqueViolation:
                conn.rollback()
                error = "An account with this email already exists."

            finally:
                conn.close()

    return render_template(
        "register.html",
        error=error
    )


# USER LOGIN
@app.route("/login", methods=["GET", "POST"])
def login():

    error = None

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        conn = get_connection()

        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT * FROM users WHERE email = %s",
                    (email,)
                )

                user = cursor.fetchone()

        finally:
            conn.close()

        if user and check_password_hash(
            user["password_hash"], password
        ):

            session.clear()

            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            session["role"] = user["role"]

            if user["role"] == "admin":
                return redirect(url_for("admin"))

            return redirect(url_for("home"))

        error = "Invalid email or password."

    return render_template(
        "login.html",
        error=error
    )


# USER LOGOUT
@app.route("/logout")
def logout():

    session.clear()

    return redirect(url_for("home"))


if __name__ == "__main__":
    app.run(debug=False)
