from functools import wraps
from flask import Flask, render_template, request, redirect, session, url_for
from database import create_tables, get_connection
from werkzeug.utils import secure_filename
import os
import uuid
import sqlite3
from werkzeug.security import generate_password_hash, check_password_hash
app = Flask(__name__)

app.config["SECRET_KEY"] = os.environ.get(
    "SECRET_KEY",
    "development-secret-change-before-deployment"
)
app.config["UPLOAD_FOLDER"] = "uploads"
app.config["UPLOAD_FOLDER"] = "uploads"

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg"}

create_tables()
def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):

        if "user_id" not in session:
            return redirect(url_for("login"))

        if session.get("role") != "admin":
            return redirect(url_for("home"))

        return f(*args, **kwargs)

    return decorated_function
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):

        if "user_id" not in session:
            return redirect(url_for("login"))

        return f(*args, **kwargs)

    return decorated_function
def add_sample_franchises():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) FROM franchises")
    count = cursor.fetchone()[0]

    if count == 0:
        sample_data = [
            ("Fresh Bites", "Food", "₹5-10 Lakhs", "Kolkata",
             "A quick-service food franchise offering snacks and beverages."),

            ("Style Studio", "Fashion", "₹8-15 Lakhs", "Delhi",
             "A clothing and lifestyle retail franchise."),

            ("Tech Point", "Technology", "₹10-20 Lakhs", "Mumbai",
             "A technology retail and accessories franchise."),

            ("Daily Mart", "Retail", "₹6-12 Lakhs", "Kolkata",
             "A neighbourhood convenience store franchise."),

            ("Fit Zone", "Fitness", "₹12-25 Lakhs", "Bengaluru",
             "A fitness centre franchise with modern equipment.")
        ]

        cursor.executemany("""
            INSERT INTO franchises
            (name, category, investment, location, description)
            VALUES (?, ?, ?, ?, ?)
        """, sample_data)

    conn.commit()
    conn.close()


add_sample_franchises()


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/franchises")
def franchises():
    search = request.args.get("search", "").strip()

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT * FROM franchises
        WHERE name LIKE ?
        OR category LIKE ?
        OR location LIKE ?
        ORDER BY id DESC
    """, (f"%{search}%", f"%{search}%", f"%{search}%"))

    franchise_list = cursor.fetchall()
    conn.close()

    return render_template(
        "franchises.html",
        franchises=franchise_list,
        search=search
    )




@app.route("/apply", methods=["GET", "POST"])
@login_required
def apply():
    conn = get_connection()
    cursor = conn.cursor()

    success = False
    error = None
    application_id = None

    if request.method == "POST":
        applicant_name = request.form["applicant_name"]
        email = request.form["email"]
        phone = request.form["phone"]
        franchise_id = request.form["franchise_id"]
        message = request.form["message"]

        uploaded_file = request.files.get("document")
        document_filename = None

        if uploaded_file and uploaded_file.filename:
            original_name = secure_filename(uploaded_file.filename)
            extension = original_name.rsplit(".", 1)[-1].lower()

            if "." not in original_name or extension not in ALLOWED_EXTENSIONS:
                error = "Only PDF, PNG, JPG and JPEG files are allowed."
            else:
                document_filename = uuid.uuid4().hex + "." + extension
                uploaded_file.save(
                    os.path.join(
                        app.config["UPLOAD_FOLDER"],
                        document_filename
                    )
                )

        if not error:
            cursor.execute("""
               INSERT INTO applications
(applicant_name, email, phone, franchise_id,
 message, document_filename, user_id)
VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
    applicant_name,
    email,
    phone,
    franchise_id,
    message,
    document_filename,
    session["user_id"]
))

            conn.commit()

            # Get the automatically generated Application ID
            application_id = cursor.lastrowid
            success = True

    cursor.execute("SELECT id, name FROM franchises ORDER BY name")
    franchise_list = cursor.fetchall()

    conn.close()

    return render_template(
        "apply.html",
        franchises=franchise_list,
        success=success,
        error=error,
        application_id=application_id
    )


@app.route("/dashboard")
@login_required
def dashboard():

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT applications.*,
               franchises.name AS franchise_name
        FROM applications
        JOIN franchises
        ON applications.franchise_id = franchises.id
        WHERE applications.user_id = ?
        ORDER BY applications.id DESC
    """, (session["user_id"],))

    applications = cursor.fetchall()
    conn.close()

    return render_template(
        "dashboard.html",
        applications=applications
    )




@app.route("/track", methods=["GET", "POST"])
@login_required
def track():
    application = None
    error = None

    if request.method == "POST":
        application_id = request.form.get("application_id")

        conn = get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT applications.*,
       franchises.name AS franchise_name
FROM applications
JOIN franchises
ON applications.franchise_id = franchises.id
WHERE applications.id = ?
AND applications.user_id = ?
        """, (application_id, session["user_id"]))

        application = cursor.fetchone()
        conn.close()

        if application is None:
            error = "No application found with this ID."

    return render_template(
        "track.html",
        application=application,
        error=error
    )



@app.route("/admin")
@admin_required
def admin():
    conn = get_connection()
    cursor = conn.cursor()

    # Get all applications with franchise names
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
    cursor.execute("SELECT * FROM franchises ORDER BY id DESC")
    franchises = cursor.fetchall()

    # Dashboard statistics
    total_applications = len(applications)
    total_franchises = len(franchises)

    cursor.execute("""
        SELECT COUNT(*) FROM applications
        WHERE status = 'Pending'
    """)
    pending_applications = cursor.fetchone()[0]

    conn.close()

    return render_template(
        "admin.html",
        applications=applications,
        franchises=franchises,
        total_applications=total_applications,
        total_franchises=total_franchises,
        pending_applications=pending_applications
    )

@app.route("/admin/update_status/<int:application_id>", methods=["POST"])
@admin_required
def update_status(application_id):
    new_status = request.form.get("status")

    allowed_statuses = ["Pending", "Approved", "Rejected"]

    if new_status not in allowed_statuses:
        return "Invalid application status", 400

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE applications
        SET status = ?
        WHERE id = ?
    """, (new_status, application_id))

    conn.commit()
    conn.close()

    return redirect("/admin")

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
    cursor = conn.cursor()

    cursor.execute("""
        INSERT INTO franchises
        (name, category, investment, location, description)
        VALUES (?, ?, ?, ?, ?)
    """, (name, category, investment, location, description))

    conn.commit()
    conn.close()

    return redirect("/admin")

@app.route("/admin/edit_franchise/<int:franchise_id>", methods=["POST"])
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
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE franchises
        SET name = ?,
            category = ?,
            investment = ?,
            location = ?,
            description = ?
        WHERE id = ?
    """, (name, category, investment, location, description,
          franchise_id))

    conn.commit()
    conn.close()

    return redirect("/admin")

@app.route("/admin/delete_franchise/<int:franchise_id>", methods=["POST"])
@admin_required
def delete_franchise(franchise_id):
    conn = get_connection()
    cursor = conn.cursor()

    # Check whether applications exist for this franchise
    cursor.execute("""
        SELECT COUNT(*) FROM applications
        WHERE franchise_id = ?
    """, (franchise_id,))

    application_count = cursor.fetchone()[0]

    if application_count > 0:
        conn.close()
        return "Cannot delete this franchise because applications are associated with it."

    cursor.execute("""
        DELETE FROM franchises
        WHERE id = ?
    """, (franchise_id,))

    conn.commit()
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
            cursor = conn.cursor()

            try:
                cursor.execute("""
                    INSERT INTO users (name, email, password_hash)
                    VALUES (?, ?, ?)
                """, (name, email, password_hash))

                conn.commit()
                conn.close()

                return redirect(url_for("login"))

            except sqlite3.IntegrityError:
                conn.close()
                error = "An account with this email already exists."

    return render_template("register.html", error=error)


# USER LOGIN

@app.route("/login", methods=["GET", "POST"])
def login():
    error = None

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        conn = get_connection()
        cursor = conn.cursor()

        cursor.execute(
            "SELECT * FROM users WHERE email = ?",
            (email,)
        )

        user = cursor.fetchone()
        conn.close()

        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            session["role"] = user["role"]

            if user["role"] == "admin":
                return redirect(url_for("admin"))

            return redirect(url_for("home"))

        error = "Invalid email or password."

    return render_template("login.html", error=error)


# USER LOGOUT

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))

if __name__ == "__main__":
    app.run(debug=True)
