
# =========================
# IMPORTS
# =========================

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    session,
    Response,
    current_app
)

import pymysql
import csv
import io
import os
import uuid
import smtplib

from email.message import EmailMessage
from werkzeug.utils import secure_filename
from dotenv import load_dotenv
from datetime import datetime, timedelta
from flask import send_from_directory
from pathlib import Path
from itsdangerous import (
    URLSafeTimedSerializer,
    SignatureExpired,
    BadSignature
)

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression


# =========================
# ENVIRONMENT VARIABLES
# =========================

load_dotenv()


# =========================
# FLASK APPLICATION
# =========================

app = Flask(__name__)
# Attachment settings
UPLOAD_FOLDER = os.path.join(app.instance_path, "uploads")
ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "pdf"}

os.makedirs(UPLOAD_FOLDER, exist_ok=True)

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024


# =========================
# SECRET KEY
# =========================

app.secret_key = os.environ["SECRET_KEY"]


# =========================
# SESSION SECURITY
# =========================

app.config.update(

    # Prevent JavaScript from accessing session cookies
    SESSION_COOKIE_HTTPONLY=True,

    # Reduce cross-site cookie transmission
    SESSION_COOKIE_SAMESITE="Lax",

    # False for local HTTP development
    # Change to True when using HTTPS
    SESSION_COOKIE_SECURE=False,

    # Session lifetime
    PERMANENT_SESSION_LIFETIME=timedelta(hours=2)

)


# =========================
# DATABASE CONNECTION
# =========================


def get_db_connection():
    return pymysql.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME"),
        cursorclass=pymysql.cursors.DictCursor
    )



# =========================
# EMAIL CONFIGURATION
# =========================

def send_reset_email(to_email, reset_link):

    sender_email = os.getenv("MAIL_USERNAME")
    app_password = os.getenv("MAIL_APP_PASSWORD")

    if not sender_email or not app_password:
        raise RuntimeError("Gmail settings are missing.")

    message = EmailMessage()
    message["Subject"] = "SolveX - Reset Your Password"
    message["From"] = sender_email
    message["To"] = to_email

    message.set_content(f"""
Hello,

We received a request to reset your SolveX password.

Use the following link to create a new password:

{reset_link}

This link will expire in 30 minutes.

If you did not request this, please ignore this email.

SolveX Team
""")

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as server:
        server.login(sender_email, app_password)
        server.send_message(message)

# =========================
# FORGOT PASSWORD
# =========================

@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():

    message = None

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()

        # Same message for existing and unknown emails
        message = (
            "If this email is registered, "
            "a password reset link will be sent."
        )

        connection = get_db_connection()

        try:
            with connection.cursor() as cursor:
                cursor.execute("""
                    SELECT id, email, password
                    FROM users
                    WHERE email = %s
                """, (email,))

                user = cursor.fetchone()

            if user:
                serializer = URLSafeTimedSerializer(
                    current_app.config["SECRET_KEY"]
                )

                # Token tied to the user's current password
                token = serializer.dumps(
                    {
                        "user_id": user["id"],
                        "password": user["password"]
                    },
                    salt="solvex-password-reset"
                )

                reset_link = url_for(
                    "reset_password",
                    token=token,
                    _external=True
                )

                send_reset_email(user["email"], reset_link)

        finally:
            connection.close()

    return render_template(
        "forgot_password.html",
        message=message
    )

# =========================
# RESET PASSWORD
# =========================

@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):

    serializer = URLSafeTimedSerializer(
        current_app.config["SECRET_KEY"]
    )

    try:
        data = serializer.loads(
            token,
            salt="solvex-password-reset",
            max_age=1800
        )

    except (SignatureExpired, BadSignature):
        return "This reset link is invalid or has expired.", 400

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT id, password
                FROM users
                WHERE id = %s
            """, (data["user_id"],))

            user = cursor.fetchone()

            if not user or user["password"] != data["password"]:
                return "This reset link is no longer valid.", 400

            error = None

            if request.method == "POST":

                new_password = request.form.get(
                    "new_password", ""
                )

                confirm_password = request.form.get(
                    "confirm_password", ""
                )

                if len(new_password) < 8:
                    error = "Password must be at least 8 characters."

                elif new_password != confirm_password:
                    error = "Passwords do not match."

                else:
                    hashed_password = generate_password_hash(
                        new_password
                    )

                    cursor.execute("""
                        UPDATE users
                        SET password = %s
                        WHERE id = %s
                          AND password = %s
                    """, (
                        hashed_password,
                        user["id"],
                        user["password"]
                    ))

                    if cursor.rowcount != 1:
                        connection.rollback()
                        return "This reset link is no longer valid.", 400

                    connection.commit()

                    return redirect(url_for("login"))

    finally:
        connection.close()

    return render_template(
        "reset_password.html",
        error=error
    )

# =========================
# AI COMPLAINT CLASSIFICATION
# =========================

def classify_complaint(description):

    dataset_path = Path(__file__).parent / "complaints_dataset.csv"

    training_texts = []
    training_labels = []

    with open(dataset_path, "r", encoding="utf-8") as file:
        reader = csv.DictReader(file)

        for row in reader:
            training_texts.append(row["description"])
            training_labels.append(row["category"])

    vectorizer = TfidfVectorizer()

    X = vectorizer.fit_transform(training_texts)

    model = LogisticRegression()

    model.fit(X, training_labels)

    complaint_vector = vectorizer.transform([description])

    prediction = model.predict(complaint_vector)

    return prediction[0]
# =========================
# AI SENTIMENT ANALYSIS
# =========================

def analyze_sentiment(description):

    positive_words = [
        "good",
        "great",
        "excellent",
        "happy",
        "satisfied",
        "thank",
        "thanks",
        "helpful",
        "perfect",
        "love"
    ]

    negative_words = [
        "bad",
        "terrible",
        "awful",
        "angry",
        "hate",
        "problem",
        "issue",
        "failed",
        "failure",
        "wrong",
        "delay",
        "delayed",
        "refund",
        "complaint",
        "disappointed",
        "unhappy",
        "poor"
    ]

    text = description.lower()

    positive_score = 0
    negative_score = 0

    for word in positive_words:
        if word in text:
            positive_score += 1

    for word in negative_words:
        if word in text:
            negative_score += 1

    if negative_score > positive_score:
        return "Negative"

    elif positive_score > negative_score:
        return "Positive"

    else:
        return "Neutral"


# =========================
# AI PRIORITY DETECTION
# =========================

def analyze_priority(description):

    text = description.lower()

    urgent_words = [
        "urgent",
        "emergency",
        "critical",
        "immediately",
        "asap",
        "serious",
        "danger",
        "unsafe"
    ]

    high_words = [
        "angry",
        "very angry",
        "terrible",
        "worst",
        "important",
        "complaint",
        "disappointed",
        "unhappy"
    ]

    medium_words = [
        "problem",
        "issue",
        "delay",
        "delayed",
        "wrong",
        "failed",
        "failure"
    ]

    for word in urgent_words:
        if word in text:
            return "Urgent"

    for word in high_words:
        if word in text:
            return "High"

    for word in medium_words:
        if word in text:
            return "Medium"

    return "Low"


# =========================
# AI SMART ROUTING
# =========================

def assign_department(category):

    if category == "Billing":
        return "Finance"

    elif category == "Technical":
        return "IT"

    elif category == "Service":
        return "Customer Service"

    return "Customer Service"


# =========================
# HOME
# =========================

@app.route("/")
def home():

    return render_template("splash.html")



# =========================
# LOGIN
# =========================

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        connection = get_db_connection()

        try:
            with connection.cursor() as cursor:

                # Find user by email only
                cursor.execute("""
                    SELECT *
                    FROM users
                    WHERE email = %s
                """, (email,))

                user = cursor.fetchone()

                password_valid = False

                if user and user.get("password"):

                    stored_password = user["password"]

                    # Check hashed password
                    if stored_password.startswith(
                        ("scrypt:", "pbkdf2:")
                    ):
                        password_valid = check_password_hash(
                            stored_password,
                            password
                        )

                    # Support existing plaintext passwords
                    else:
                        if stored_password == password:

                            password_valid = True

                            # Upgrade old password to hash
                            hashed_password = generate_password_hash(
                                password
                            )

                            cursor.execute("""
                                UPDATE users
                                SET password = %s
                                WHERE id = %s
                            """, (
                                hashed_password,
                                user["id"]
                            ))

                            connection.commit()

                if password_valid:

                    session["user_id"] = user["id"]
                    session["user_name"] = user["full_name"]
                    session["role"] = user["role"]

                    if user["role"] == "admin":
                        return redirect(
                            url_for("admin_dashboard")
                        )

                    elif user["role"] == "employee":
                        return redirect(
                            url_for("employee_dashboard")
                        )

                    else:
                        return redirect(
                            url_for("customer_dashboard")
                        )

                return render_template(
    "login.html",
    error="Invalid email or password.",
    email=email
)
        finally:
            connection.close()

    return render_template("login.html")



# =========================
# SIGN UP
# =========================

@app.route("/signup", methods=["GET", "POST"])
def signup():

    if request.method == "POST":

        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        # Validate required fields
        if not full_name or not email or not password:
            return render_template(
                "signup.html",
                error="Please fill in all required fields."
            )

        # Check password length
        if len(password) < 8:
            return render_template(
                "signup.html",
                error="Password must be at least 8 characters."
            )

        # Confirm password
        if password != confirm_password:
            return render_template(
                "signup.html",
                error="Passwords do not match."
            )

        connection = get_db_connection()

        try:
            with connection.cursor() as cursor:

                # Check if email already exists
                cursor.execute("""
                    SELECT id
                    FROM users
                    WHERE email = %s
                """, (email,))

                existing_user = cursor.fetchone()

                if existing_user:
                    return render_template(
                        "signup.html",
                        error="This email is already registered."
                    )

                # Hash password before saving
                hashed_password = generate_password_hash(password)

                # Create customer account
                cursor.execute("""
                    INSERT INTO users
                    (full_name, email, phone, password, role)
                    VALUES (%s, %s, %s, %s, %s)
                """, (
                    full_name,
                    email,
                    phone,
                    hashed_password,
                    "customer"
                ))

            connection.commit()

            return redirect(url_for("login"))

        finally:
            connection.close()

    return render_template("signup.html")



# =========================
# CUSTOMER DASHBOARD
# =========================

@app.route("/customer/dashboard")
def customer_dashboard():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "customer":
        return "Access Denied", 403

    user_id = session["user_id"]
    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            # Dashboard Statistics
            cursor.execute("""
                SELECT
                    COUNT(*) AS total,
                    SUM(
                        CASE WHEN status = 'In Progress'
                        THEN 1 ELSE 0 END
                    ) AS in_progress,
                    SUM(
                        CASE WHEN status = 'Resolved'
                        THEN 1 ELSE 0 END
                    ) AS resolved
                FROM complaints
                WHERE user_id = %s
            """, (user_id,))

            counts = cursor.fetchone()

            total_complaints = counts["total"]
            in_progress_complaints = counts["in_progress"] or 0
            resolved_complaints = counts["resolved"] or 0

            # Urgent Complaints
            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints c
                LEFT JOIN complaint_analysis a
                    ON a.complaint_id = c.id
                WHERE c.user_id = %s
                  AND COALESCE(a.priority, c.priority) = 'Urgent'
            """, (user_id,))

            urgent_complaints = cursor.fetchone()["total"]

            # User Information
            cursor.execute("""
                SELECT id, full_name, email, phone, role
                FROM users
                WHERE id = %s
            """, (user_id,))

            user = cursor.fetchone()

            # Unread Notifications
            cursor.execute("""
                SELECT COUNT(*) AS unread_count
                FROM notifications
                WHERE user_id = %s
                  AND is_read = FALSE
            """, (user_id,))

            unread_notifications = cursor.fetchone()["unread_count"]

            # Recent Complaints
            cursor.execute("""
                SELECT
                    c.complaint_id,
                    c.subject,
                    c.status,
                    c.created_at,
                    COALESCE(a.category, c.category) AS category,
                    COALESCE(a.priority, c.priority) AS priority
                FROM complaints c
                LEFT JOIN complaint_analysis a
                    ON a.complaint_id = c.id
                WHERE c.user_id = %s
                ORDER BY c.created_at DESC, c.id DESC
                LIMIT 4
            """, (user_id,))

            recent_complaints = cursor.fetchall()

            # AI Sentiment Statistics
            cursor.execute("""
                SELECT
                    COALESCE(a.sentiment, c.sentiment) AS sentiment,
                    COUNT(*) AS total
                FROM complaints c
                LEFT JOIN complaint_analysis a
                    ON a.complaint_id = c.id
                WHERE c.user_id = %s
                GROUP BY COALESCE(a.sentiment, c.sentiment)
            """, (user_id,))

            sentiment_counts = cursor.fetchall()

            sentiment_total = sum(
                row["total"] for row in sentiment_counts
            )

            sentiment_percentages = {
                "Negative": 0,
                "Neutral": 0,
                "Positive": 0
            }

            if sentiment_total:
                for row in sentiment_counts:
                    sentiment = row["sentiment"]

                    if sentiment in sentiment_percentages:
                        sentiment_percentages[sentiment] = round(
                            row["total"] * 100 / sentiment_total, 1
                        )

            # Top Complaint Category
            cursor.execute("""
                SELECT
                    COALESCE(a.category, c.category) AS category,
                    COUNT(*) AS total
                FROM complaints c
                LEFT JOIN complaint_analysis a
                    ON a.complaint_id = c.id
                WHERE c.user_id = %s
                  AND COALESCE(a.category, c.category) IS NOT NULL
                GROUP BY COALESCE(a.category, c.category)
                ORDER BY total DESC, category ASC
                LIMIT 1
            """, (user_id,))

            top_row = cursor.fetchone()

            top_category = (
                top_row["category"] if top_row else None
            )

    finally:
        connection.close()

    return render_template(
        "customer_dashboard.html",
        user_name=session.get("user_name"),
        user=user,
        unread_notifications=unread_notifications,
        total_complaints=total_complaints,
        in_progress_complaints=in_progress_complaints,
        resolved_complaints=resolved_complaints,
        urgent_complaints=urgent_complaints,
        recent_complaints=recent_complaints,
        sentiment_percentages=sentiment_percentages,
        top_category=top_category
    )



# =========================
# NEW COMPLAINT
# =========================

@app.route("/customer/complaint/new", methods=["GET", "POST"])
def new_complaint():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if request.method == "POST":

        subject = request.form.get("subject")
        description = request.form.get("description")
                # Attachment handling
        attachment = request.files.get("attachment")
        attachment_name = None

        if attachment and attachment.filename:

            filename = secure_filename(attachment.filename)

            extension = filename.rsplit(".", 1)[-1].lower()

            if "." not in filename or extension not in ALLOWED_EXTENSIONS:
                return render_template(
                    "submit_complaint.html",
                    error="Only JPG, JPEG, PNG and PDF files are allowed."
                )

            header = attachment.read(16)
            attachment.seek(0)

            valid_file = (
                (extension in {"jpg", "jpeg"} and
                 header.startswith(b"\xff\xd8\xff"))
                or
                (extension == "png" and
                 header.startswith(b"\x89PNG\r\n\x1a\n"))
                or
                (extension == "pdf" and
                 header.startswith(b"%PDF-"))
            )

            if not valid_file:
                return render_template(
                    "submit_complaint.html",
                    error="Invalid attachment file."
                )

            attachment_name = f"{uuid.uuid4().hex}.{extension}"
        # =========================
        # AI ANALYSIS
        # =========================

        category = classify_complaint(description)
        sentiment = analyze_sentiment(description)
        priority = analyze_priority(description)

        # =========================
        # AI SMART ROUTING
        # =========================

        department = assign_department(category)

        connection = get_db_connection()

        try:

            with connection.cursor() as cursor:

                # =========================
                # GENERATE COMPLAINT ID
                # =========================

                cursor.execute(
                    "SELECT COUNT(*) AS total FROM complaints"
                )

                result = cursor.fetchone()
                number = result["total"] + 1
                complaint_id = f"SLX-{1024 + number}"

                
                # =========================
                # INSERT COMPLAINT
                # =========================

                # Get department ID
                cursor.execute("""
                    SELECT department_id
                    FROM departments
                    WHERE department_name = %s
                """, (department,))

                department_row = cursor.fetchone()

                if not department_row:
                    raise ValueError(
                        f"Department not found: {department}"
                    )

                department_id = department_row["department_id"]

                              # Save complaint
                sql = """
                    INSERT INTO complaints
                    (
                        complaint_id,
                        user_id,
                        subject,
                        description,
                        category,
                        sentiment,
                        priority,
                        department,
                        department_id,
                        status,
                        attachment
                    )
                    VALUES (%s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s, %s)
                """

                cursor.execute(sql, (
                    complaint_id,
                    session["user_id"],
                    subject,
                    description,
                    category,
                    sentiment,
                    priority,
                    department,
                    department_id,
                    "Pending",
                    attachment_name
                ))

                # Get new complaint database ID
                new_complaint_id = cursor.lastrowid

                # Save AI analysis
                cursor.execute("""
                    INSERT INTO complaint_analysis
                    (
                        complaint_id,
                        category,
                        sentiment,
                        priority
                    )
                    VALUES (%s, %s, %s, %s)
                """, (
                    new_complaint_id,
                    category,
                    sentiment,
                    priority
                ))


                # =========================
                # NEW EMPLOYEE NOTIFICATIONS
                # =========================

                cursor.execute("""
                    SELECT id
                    FROM users
                    WHERE role = 'employee'
                """)

                employees = cursor.fetchall()

                for employee in employees:

                    notification_title = "New Complaint Received"

                    notification_message = (
                        f"New complaint #{complaint_id}: {subject}. "
                        f"Department: {department}. "
                        f"Priority: {priority}."
                    )

                    notification_type = (
                        "urgent"
                        if priority == "Urgent"
                        else "info"
                    )

                    cursor.execute("""
                        INSERT INTO notifications
                        (
                            user_id,
                            complaint_id,
                            title,
                            message,
                            type
                        )
                        VALUES (%s, %s, %s, %s, %s)
                    """, (
                        employee["id"],
                        complaint_id,
                        notification_title,
                        notification_message,
                        notification_type
                    ))
            # Save attachment
            if attachment_name:
                attachment.save(
                    os.path.join(
                        app.config["UPLOAD_FOLDER"],
                        attachment_name
                    )
                )
            connection.commit()

            return redirect(
                url_for("my_complaints")
            )

        finally:
            connection.close()

    return render_template("submit_complaint.html")



# =========================
# MY COMPLAINTS
# =========================

@app.route("/customer/complaints")
def my_complaints():

    if "user_id" not in session:

        return redirect(url_for("login"))

    connection = get_db_connection()

    try:

        with connection.cursor() as cursor:

            
            sql = """
                SELECT
                    c.*,
                    COALESCE(a.category, c.category) AS ai_category,
                    COALESCE(a.sentiment, c.sentiment) AS ai_sentiment,
                    COALESCE(a.priority, c.priority) AS ai_priority,
                    COALESCE(d.department_name, c.department) AS assigned_department
                FROM complaints c
                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id
                LEFT JOIN departments d
                    ON c.department_id = d.department_id
                WHERE c.user_id = %s
                ORDER BY c.created_at DESC
            """


            cursor.execute(
                sql,
                (session["user_id"],)
            )

            complaints = cursor.fetchall()

    finally:

        connection.close()

    return render_template(
        "my_complaints.html",
        complaints=complaints
    )


# =========================
# CUSTOMER COMPLAINT DETAILS
# =========================

@app.route("/customer/complaint/<complaint_id>")
def complaint_details(complaint_id):

    if "user_id" not in session:

        return redirect(url_for("login"))

    connection = get_db_connection()

    try:

        with connection.cursor() as cursor:

            
            sql = """
                SELECT
                    c.*,
                    COALESCE(a.category, c.category) AS ai_category,
                    COALESCE(a.sentiment, c.sentiment) AS ai_sentiment,
                    COALESCE(a.priority, c.priority) AS ai_priority,
                    COALESCE(d.department_name, c.department) AS assigned_department
                FROM complaints c
                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id
                LEFT JOIN departments d
                    ON c.department_id = d.department_id
                WHERE c.complaint_id = %s
                  AND c.user_id = %s
            """


            cursor.execute(
                sql,
                (
                    complaint_id,
                    session["user_id"]
                )
            )

            complaint = cursor.fetchone()

    finally:

        connection.close()

    if not complaint:

        return "Complaint not found."

    return render_template(
        "complaint_details.html",
        complaint=complaint
    )

@app.route("/customer/attachment/<complaint_id>")
def download_attachment(complaint_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT attachment
                FROM complaints
                WHERE complaint_id = %s
                AND user_id = %s
            """, (
                complaint_id,
                session["user_id"]
            ))

            complaint = cursor.fetchone()

    finally:
        connection.close()

    if not complaint or not complaint["attachment"]:
        return "Attachment not found.", 404

    return send_from_directory(
        app.config["UPLOAD_FOLDER"],
        complaint["attachment"],
        as_attachment=True
    )
# =========================
# NOTIFICATIONS
# =========================

@app.route("/customer/notifications")
def notifications():

    if "user_id" not in session:

        return redirect(url_for("login"))

    user_id = session["user_id"]

    connection = get_db_connection()

    try:

        with connection.cursor() as cursor:

            # Get notifications for logged-in customer

            cursor.execute("""
                SELECT
                    id,
                    complaint_id,
                    title,
                    message,
                    type,
                    is_read,
                    created_at
                FROM notifications
                WHERE user_id = %s
                ORDER BY created_at DESC
            """, (user_id,))

            notifications = cursor.fetchall()

            # Count unread notifications

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM notifications
                WHERE user_id = %s
                AND is_read = FALSE
            """, (user_id,))

            unread_count = cursor.fetchone()["total"]

    finally:

        connection.close()

    return render_template(
        "notifications.html",
        notifications=notifications,
        unread_count=unread_count
    )

# =========================
# EMPLOYEE NOTIFICATIONS
# =========================

@app.route("/employee/notifications")
def employee_notifications():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") not in ["employee", "admin"]:
        return "Access Denied", 403

    user_id = session["user_id"]

    connection = get_db_connection()

    try:

        with connection.cursor() as cursor:

            # Get notifications for logged-in employee/admin

            cursor.execute("""
                SELECT
                    id,
                    complaint_id,
                    title,
                    message,
                    type,
                    is_read,
                    created_at
                FROM notifications
                WHERE user_id = %s
                ORDER BY created_at DESC
            """, (user_id,))

            notifications = cursor.fetchall()

            # Count unread notifications

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM notifications
                WHERE user_id = %s
                AND is_read = FALSE
            """, (user_id,))

            unread_count = cursor.fetchone()["total"]

    finally:

        connection.close()

    return render_template(
        "employee_notifications.html",
        notifications=notifications,
        unread_count=unread_count
    )
# =========================
# EMPLOYEE MARK NOTIFICATION AS READ
# =========================

@app.route(
    "/employee/notifications/read/<int:notification_id>",
    methods=["POST"]
)
def mark_employee_notification_read(notification_id):

    if "user_id" not in session:
        return {"success": False}, 401

    if session.get("role") not in ["employee", "admin"]:
        return {"success": False}, 403

    user_id = session["user_id"]

    connection = get_db_connection()

    try:

        with connection.cursor() as cursor:

            cursor.execute("""
                UPDATE notifications
                SET is_read = TRUE
                WHERE id = %s
                AND user_id = %s
            """, (notification_id, user_id))

        connection.commit()

    finally:

        connection.close()

    return {"success": True}


# =========================
# EMPLOYEE MARK ALL NOTIFICATIONS AS READ
# =========================

@app.route(
    "/employee/notifications/read-all",
    methods=["POST"]
)
def mark_all_employee_notifications_read():

    if "user_id" not in session:
        return {"success": False}, 401

    if session.get("role") not in ["employee", "admin"]:
        return {"success": False}, 403

    user_id = session["user_id"]

    connection = get_db_connection()

    try:

        with connection.cursor() as cursor:

            cursor.execute("""
                UPDATE notifications
                SET is_read = TRUE
                WHERE user_id = %s
                AND is_read = FALSE
            """, (user_id,))

        connection.commit()

    finally:

        connection.close()

    return {"success": True}
# =========================
# MARK NOTIFICATION AS READ
# =========================

@app.route(
    "/customer/notifications/read/<int:notification_id>",
    methods=["POST"]
)
def mark_notification_read(notification_id):

    if "user_id" not in session:

        return {"success": False}, 401

    user_id = session["user_id"]

    connection = get_db_connection()

    try:

        with connection.cursor() as cursor:

            cursor.execute("""
                UPDATE notifications
                SET is_read = TRUE
                WHERE id = %s
                AND user_id = %s
            """, (notification_id, user_id))

        connection.commit()

    finally:

        connection.close()

    return {"success": True}


# =========================
# MARK ALL NOTIFICATIONS AS READ
# =========================

@app.route(
    "/customer/notifications/read-all",
    methods=["POST"]
)
def mark_all_notifications_read():

    if "user_id" not in session:

        return {"success": False}, 401

    user_id = session["user_id"]

    connection = get_db_connection()

    try:

        with connection.cursor() as cursor:

            cursor.execute("""
                UPDATE notifications
                SET is_read = TRUE
                WHERE user_id = %s
                AND is_read = FALSE
            """, (user_id,))

        connection.commit()

    finally:

        connection.close()

    return {"success": True}





# =========================
# ADMIN DASHBOARD
# =========================

@app.route("/admin/dashboard")
def admin_dashboard():

    # Check login
    if "user_id" not in session:
        return redirect(url_for("login"))

    # Admin access only
    if session.get("role") != "admin":
        return "Access Denied", 403

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            # =========================
            # CURRENT ADMIN INFORMATION
            # =========================

            cursor.execute("""
                SELECT
                    id,
                    full_name,
                    email,
                    phone,
                    role,
                    created_at
                FROM users
                WHERE id = %s
                  AND role = 'admin'
            """, (session["user_id"],))

            admin_info = cursor.fetchone()

            if not admin_info:
                return "Admin account not found.", 404

            # =========================
            # TOTAL USERS
            # =========================

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM users
            """)
            total_users = cursor.fetchone()["total"]

            # =========================
            # TOTAL CUSTOMERS
            # =========================

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM users
                WHERE role = 'customer'
            """)
            total_customers = cursor.fetchone()["total"]

            # =========================
            # TOTAL EMPLOYEES
            # =========================

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM users
                WHERE role = 'employee'
            """)
            total_employees = cursor.fetchone()["total"]

            # =========================
            # TOTAL COMPLAINTS
            # =========================

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints
            """)
            total_complaints = cursor.fetchone()["total"]

            # =========================
            # PENDING COMPLAINTS
            # =========================

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints
                WHERE status = 'Pending'
            """)
            pending_complaints = cursor.fetchone()["total"]

            # =========================
            # IN PROGRESS COMPLAINTS
            # =========================

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints
                WHERE status = 'In Progress'
            """)
            in_progress_complaints = cursor.fetchone()["total"]

            # =========================
            # RESOLVED COMPLAINTS
            # =========================

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints
                WHERE status = 'Resolved'
            """)
            resolved_complaints = cursor.fetchone()["total"]

            # =========================
            # URGENT COMPLAINTS
            # =========================

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints c
                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id
                WHERE COALESCE(
                    a.priority,
                    c.priority
                ) = 'Urgent'
            """)
            urgent_complaints = cursor.fetchone()["total"]

            # =========================
            # SYSTEM OVERVIEW STATISTICS
            # =========================

            # AI Analysis Coverage
            cursor.execute("""
                SELECT COUNT(DISTINCT c.id) AS total
                FROM complaints c
                INNER JOIN complaint_analysis a
                    ON c.id = a.complaint_id
                WHERE a.category IS NOT NULL
                  AND a.sentiment IS NOT NULL
                  AND a.priority IS NOT NULL
            """)

            analyzed_complaints = cursor.fetchone()["total"]

            if total_complaints > 0:
                ai_coverage = round(
                    analyzed_complaints / total_complaints * 100
                )

                in_progress_percentage = round(
                    in_progress_complaints / total_complaints * 100
                )

                resolved_percentage = round(
                    resolved_complaints / total_complaints * 100
                )

                pending_percentage = round(
                    pending_complaints / total_complaints * 100
                )

            else:
                ai_coverage = 0
                in_progress_percentage = 0
                resolved_percentage = 0
                pending_percentage = 0

            # =========================
            # RECENT COMPLAINTS + AI
            # =========================

            cursor.execute("""
                SELECT
                    c.*,
                    u.full_name AS full_name,
                    u.full_name AS customer_name,
                    u.email AS customer_email,

                    COALESCE(
                        a.category,
                        c.category
                    ) AS ai_category,

                    COALESCE(
                        a.sentiment,
                        c.sentiment
                    ) AS ai_sentiment,

                    COALESCE(
                        a.priority,
                        c.priority
                    ) AS ai_priority,

                    COALESCE(
                        d.department_name,
                        c.department
                    ) AS assigned_department

                FROM complaints c

                JOIN users u
                    ON c.user_id = u.id

                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id

                LEFT JOIN departments d
                    ON c.department_id = d.department_id

                ORDER BY c.created_at DESC, c.id DESC
                LIMIT 10
            """)

            recent_complaints = cursor.fetchall()

            # =========================
            # RECENT USERS
            # =========================

            cursor.execute("""
                SELECT
                    id,
                    full_name,
                    email,
                    phone,
                    role,
                    created_at
                FROM users
                ORDER BY created_at DESC
                LIMIT 10
            """)

            users = cursor.fetchall()

    finally:
        connection.close()

    # =========================
    # RENDER ADMIN DASHBOARD
    # =========================

    return render_template(
        "admin_dashboard.html",

        # Current admin
        admin_info=admin_info,

        # User statistics
        total_users=total_users,
        total_customers=total_customers,
        total_employees=total_employees,

        # Complaint statistics
        total_complaints=total_complaints,
        pending_complaints=pending_complaints,
        in_progress_complaints=in_progress_complaints,
        resolved_complaints=resolved_complaints,
        urgent_complaints=urgent_complaints,

        # System overview
        ai_coverage=ai_coverage,
        in_progress_percentage=in_progress_percentage,
        resolved_percentage=resolved_percentage,
        pending_percentage=pending_percentage,

        # Tables
        recent_complaints=recent_complaints,
        complaints=recent_complaints,
        users=users
    )



# =========================
# ADMIN - ALL COMPLAINTS
# =========================

@app.route("/admin/complaints")
def admin_all_complaints():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "admin":
        return "Access Denied", 403

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            # =========================
            # ADMIN INFORMATION
            # =========================

            cursor.execute("""
                SELECT
                    id,
                    full_name,
                    email,
                    phone,
                    role,
                    created_at
                FROM users
                WHERE id = %s
                  AND role = 'admin'
            """, (session["user_id"],))

            admin_info = cursor.fetchone()

            if not admin_info:
                return "Admin account not found.", 404

            # =========================
            # GET ALL COMPLAINTS + AI
            # =========================

            cursor.execute("""
                SELECT
                    c.*,
                    u.full_name AS customer_name,
                    u.email AS customer_email,
                    u.phone AS customer_phone,

                    COALESCE(
                        a.category,
                        c.category
                    ) AS ai_category,

                    COALESCE(
                        a.sentiment,
                        c.sentiment
                    ) AS ai_sentiment,

                    COALESCE(
                        a.priority,
                        c.priority
                    ) AS ai_priority,

                    COALESCE(
                        d.department_name,
                        c.department
                    ) AS assigned_department

                FROM complaints c

                JOIN users u
                    ON c.user_id = u.id

                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id

                LEFT JOIN departments d
                    ON c.department_id = d.department_id

                ORDER BY c.created_at DESC, c.id DESC
            """)

            complaints = cursor.fetchall()

            # =========================
            # TOTAL COMPLAINTS
            # =========================

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints
            """)

            total_complaints = cursor.fetchone()["total"]

            # =========================
            # PENDING COMPLAINTS
            # =========================

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints
                WHERE status = 'Pending'
            """)

            pending_complaints = cursor.fetchone()["total"]

            # =========================
            # IN PROGRESS COMPLAINTS
            # =========================

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints
                WHERE status = 'In Progress'
            """)

            in_progress_complaints = cursor.fetchone()["total"]

            # =========================
            # RESOLVED COMPLAINTS
            # =========================

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints
                WHERE status = 'Resolved'
            """)

            resolved_complaints = cursor.fetchone()["total"]

            # =========================
            # URGENT COMPLAINTS + AI
            # =========================

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints c

                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id

                WHERE COALESCE(
                    a.priority,
                    c.priority
                ) = 'Urgent'
            """)

            urgent_complaints = cursor.fetchone()["total"]

            # =========================
            # AVAILABLE AI CATEGORIES
            # =========================

            cursor.execute("""
                SELECT DISTINCT
                    COALESCE(
                        a.category,
                        c.category
                    ) AS category

                FROM complaints c

                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id

                WHERE COALESCE(
                    a.category,
                    c.category
                ) IS NOT NULL

                ORDER BY category
            """)

            categories = cursor.fetchall()

    finally:
        connection.close()

    # =========================
    # RENDER TEMPLATE
    # =========================

    return render_template(
        "admin_all_complaints.html",

        admin_info=admin_info,
        complaints=complaints,
        categories=categories,

        total_complaints=total_complaints,
        pending_complaints=pending_complaints,
        in_progress_complaints=in_progress_complaints,
        resolved_complaints=resolved_complaints,
        urgent_complaints=urgent_complaints
    )

# =========================
# ADMIN - COMPLAINT DETAILS
# =========================

@app.route("/admin/complaint/<complaint_id>")
def admin_complaint_details(complaint_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "admin":
        return "Access Denied", 403

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            
            cursor.execute("""
                SELECT
                    c.*,
                    u.full_name AS customer_name,
                    u.email AS customer_email,
                    u.phone AS customer_phone,
                    COALESCE(a.category, c.category) AS ai_category,
                    COALESCE(a.sentiment, c.sentiment) AS ai_sentiment,
                    COALESCE(a.priority, c.priority) AS ai_priority,
                    COALESCE(d.department_name, c.department) AS assigned_department
                FROM complaints c
                JOIN users u
                    ON c.user_id = u.id
                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id
                LEFT JOIN departments d
                    ON c.department_id = d.department_id
                WHERE c.complaint_id = %s
            """, (complaint_id,))

            complaint = cursor.fetchone()

    finally:
        connection.close()

    if not complaint:
        return "Complaint not found.", 404

    return render_template(
        "admin_complaint_details.html",
        complaint=complaint
    )


@app.route("/admin/urgent-complaints")
def admin_urgent_complaints():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "admin":
        return "Access Denied", 403

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            # GET URGENT COMPLAINTS
            cursor.execute("""
                SELECT
                    c.*,
                    u.full_name AS customer_name,
                    u.email AS customer_email,
                    COALESCE(a.category, c.category) AS ai_category,
                    COALESCE(a.sentiment, c.sentiment) AS ai_sentiment,
                    COALESCE(a.priority, c.priority) AS ai_priority,
                    COALESCE(
                        d.department_name,
                        c.department
                    ) AS assigned_department
                FROM complaints c
                JOIN users u
                    ON c.user_id = u.id
                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id
                LEFT JOIN departments d
                    ON c.department_id = d.department_id
                WHERE COALESCE(a.priority, c.priority) = %s
                ORDER BY c.created_at DESC
            """, ("Urgent",))

            complaints = cursor.fetchall()
            urgent_count = len(complaints)

            # ADMIN INFORMATION
            cursor.execute("""
                SELECT
                    id,
                    full_name,
                    email,
                    phone,
                    role,
                    created_at
                FROM users
                WHERE id = %s
                  AND role = 'admin'
            """, (session["user_id"],))

            admin_info = cursor.fetchone()

            if not admin_info:
                return "Admin account not found.", 404

    finally:
        connection.close()

    return render_template(
        "admin_urgent_complaints.html",
        admin_info=admin_info,
        complaints=complaints,
        urgent_count=urgent_count
    )

@app.route("/admin/ai-insights")
def admin_ai_insights():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "admin":
        return "Access Denied", 403

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            # TOTAL COMPLAINTS
            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints
            """)
            total_complaints = cursor.fetchone()["total"]

            # URGENT COMPLAINTS
            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints c
                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id
                WHERE COALESCE(a.priority, c.priority) = 'Urgent'
            """)
            urgent_complaints = cursor.fetchone()["total"]

            # NEGATIVE COMPLAINTS
            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints c
                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id
                WHERE COALESCE(a.sentiment, c.sentiment) = 'Negative'
            """)
            negative_complaints = cursor.fetchone()["total"]

            # RESOLVED COMPLAINTS
            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints
                WHERE status = 'Resolved'
            """)
            resolved_complaints = cursor.fetchone()["total"]

            # CATEGORY DISTRIBUTION
            cursor.execute("""
                SELECT
                    COALESCE(
                        a.category,
                        c.category,
                        'Unclassified'
                    ) AS label,
                    COUNT(*) AS total
                FROM complaints c
                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id
                GROUP BY COALESCE(
                    a.category,
                    c.category,
                    'Unclassified'
                )
                ORDER BY total DESC
            """)
            categories = cursor.fetchall()

            # SENTIMENT DISTRIBUTION
            cursor.execute("""
                SELECT
                    COALESCE(
                        a.sentiment,
                        c.sentiment,
                        'Unknown'
                    ) AS label,
                    COUNT(*) AS total
                FROM complaints c
                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id
                GROUP BY COALESCE(
                    a.sentiment,
                    c.sentiment,
                    'Unknown'
                )
                ORDER BY total DESC
            """)
            sentiments = cursor.fetchall()

            # PRIORITY DISTRIBUTION
            cursor.execute("""
                SELECT
                    COALESCE(
                        a.priority,
                        c.priority,
                        'Unknown'
                    ) AS label,
                    COUNT(*) AS total
                FROM complaints c
                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id
                GROUP BY COALESCE(
                    a.priority,
                    c.priority,
                    'Unknown'
                )
                ORDER BY total DESC
            """)
            priorities = cursor.fetchall()

            # DEPARTMENT DISTRIBUTION
            cursor.execute("""
                SELECT
                    COALESCE(
                        d.department_name,
                        c.department,
                        'Unassigned'
                    ) AS label,
                    COUNT(*) AS total
                FROM complaints c
                LEFT JOIN departments d
                    ON c.department_id = d.department_id
                GROUP BY COALESCE(
                    d.department_name,
                    c.department,
                    'Unassigned'
                )
                ORDER BY total DESC
            """)
            departments = cursor.fetchall()

            # STATUS DISTRIBUTION
            cursor.execute("""
                SELECT
                    status AS label,
                    COUNT(*) AS total
                FROM complaints
                GROUP BY status
                ORDER BY total DESC
            """)
            statuses = cursor.fetchall()

            # ADMIN INFORMATION
            cursor.execute("""
                SELECT
                    id,
                    full_name,
                    email,
                    phone,
                    role,
                    created_at
                FROM users
                WHERE id = %s
                  AND role = 'admin'
            """, (session["user_id"],))

            admin_info = cursor.fetchone()

            if not admin_info:
                return "Admin account not found.", 404

    finally:
        connection.close()

    return render_template(
        "admin_ai_insights.html",
        admin_info=admin_info,
        total_complaints=total_complaints,
        urgent_complaints=urgent_complaints,
        negative_complaints=negative_complaints,
        resolved_complaints=resolved_complaints,
        categories=categories,
        sentiments=sentiments,
        priorities=priorities,
        departments=departments,
        statuses=statuses
    )

# =========================
# ADMIN - USERS MANAGEMENT
# =========================

@app.route("/admin/users")
def admin_users():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "admin":
        return "Access Denied", 403

    search = request.args.get("search", "").strip()

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            # =========================
            # ADMIN INFORMATION
            # =========================

            cursor.execute("""
                SELECT
                    id,
                    full_name,
                    email,
                    phone,
                    role,
                    created_at
                FROM users
                WHERE id = %s
                  AND role = 'admin'
            """, (session["user_id"],))

            admin_info = cursor.fetchone()

            if not admin_info:
                return "Admin account not found.", 404

            # =========================
            # CUSTOMER LIST
            # =========================

            sql = """
                SELECT
                    u.id,
                    u.full_name,
                    u.email,
                    u.phone,
                    u.role,
                    u.created_at,
                    COUNT(c.id) AS complaint_count
                FROM users u
                LEFT JOIN complaints c
                    ON c.user_id = u.id
                WHERE u.role = 'customer'
            """

            params = []

            if search:
                sql += """
                    AND (
                        u.full_name LIKE %s
                        OR u.email LIKE %s
                    )
                """

                params = [
                    f"%{search}%",
                    f"%{search}%"
                ]

            sql += """
                GROUP BY
                    u.id,
                    u.full_name,
                    u.email,
                    u.phone,
                    u.role,
                    u.created_at
                ORDER BY u.created_at DESC
            """

            cursor.execute(sql, params)
            users = cursor.fetchall()

            # =========================
            # TOTAL CUSTOMERS
            # =========================

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM users
                WHERE role = 'customer'
            """)

            total_customers = cursor.fetchone()["total"]

    finally:
        connection.close()

    return render_template(
        "admin_users.html",
        admin_info=admin_info,
        users=users,
        total_customers=total_customers,
        search=search
    )



# =========================
# ADMIN - EMPLOYEES MANAGEMENT
# =========================

@app.route("/admin/employees")
def admin_employees():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "admin":
        return "Access Denied", 403

    search = request.args.get("search", "").strip()

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            # =========================
            # ADMIN INFORMATION
            # =========================

            cursor.execute("""
                SELECT
                    id,
                    full_name,
                    email,
                    phone,
                    role,
                    created_at
                FROM users
                WHERE id = %s
                  AND role = 'admin'
            """, (session["user_id"],))

            admin_info = cursor.fetchone()

            if not admin_info:
                return "Admin account not found.", 404

            # =========================
            # EMPLOYEES LIST
            # =========================

            sql = """
                SELECT
                    id,
                    full_name,
                    email,
                    phone,
                    role,
                    created_at
                FROM users
                WHERE role = 'employee'
            """

            params = []

            if search:
                sql += """
                    AND (
                        full_name LIKE %s
                        OR email LIKE %s
                    )
                """

                params = [
                    f"%{search}%",
                    f"%{search}%"
                ]

            sql += " ORDER BY created_at DESC"

            cursor.execute(sql, params)
            employees = cursor.fetchall()

            # =========================
            # TOTAL EMPLOYEES
            # =========================

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM users
                WHERE role = 'employee'
            """)

            total_employees = cursor.fetchone()["total"]

    finally:
        connection.close()

    return render_template(
        "admin_employees.html",
        admin_info=admin_info,
        employees=employees,
        total_employees=total_employees,
        search=search
    )



# =========================
# ADMIN - ADD EMPLOYEE
# =========================

@app.route("/admin/employees/add", methods=["GET", "POST"])
def admin_add_employee():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "admin":
        return "Access Denied", 403

    error = None

    if request.method == "POST":

        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not full_name or not email or not password:
            error = "Please fill in all required fields."

        elif "@" not in email:
            error = "Please enter a valid email address."

        elif len(password) < 8:
            error = "Password must be at least 8 characters."

        elif password != confirm_password:
            error = "Passwords do not match."

        else:
            connection = get_db_connection()

            try:
                with connection.cursor() as cursor:

                    cursor.execute("""
                        SELECT id FROM users
                        WHERE email = %s
                    """, (email,))

                    existing = cursor.fetchone()

                    if existing:
                        error = "This email is already registered."

                    else:

                        # Securely hash password
                        hashed_password = generate_password_hash(
                            password
                        )

                        cursor.execute("""
                            INSERT INTO users
                            (full_name, email, phone, password, role)
                            VALUES (%s, %s, %s, %s, %s)
                        """, (
                            full_name,
                            email,
                            phone,
                            hashed_password,
                            "employee"
                        ))

                        connection.commit()

            finally:
                connection.close()

            if not error:
                return redirect(url_for("admin_employees"))

    return render_template(
        "admin_add_employee.html",
        error=error
    )


# =========================
# ADMIN - REPORTS
# =========================

@app.route("/admin/reports")
def admin_reports():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "admin":
        return "Access Denied", 403

    status = request.args.get("status", "").strip()
    priority = request.args.get("priority", "").strip()
    start_date = request.args.get("start_date", "").strip()
    end_date = request.args.get("end_date", "").strip()

    allowed_statuses = {
        "Pending",
        "In Progress",
        "Resolved"
    }

    allowed_priorities = {
        "Low",
        "Normal",
        "Medium",
        "High",
        "Urgent"
    }

    if status and status not in allowed_statuses:
        return "Invalid status filter.", 400

    if priority and priority not in allowed_priorities:
        return "Invalid priority filter.", 400

    try:
        if start_date:
            datetime.strptime(start_date, "%Y-%m-%d")

        if end_date:
            datetime.strptime(end_date, "%Y-%m-%d")

    except ValueError:
        return "Invalid date format.", 400

    if start_date and end_date and start_date > end_date:
        return "Start date must be before end date.", 400

    conditions = []
    params = []

    if status:
        conditions.append("c.status = %s")
        params.append(status)

    if priority:
        conditions.append(
            "COALESCE(a.priority, c.priority) = %s"
        )
        params.append(priority)

    if start_date:
        conditions.append("DATE(c.created_at) >= %s")
        params.append(start_date)

    if end_date:
        conditions.append("DATE(c.created_at) <= %s")
        params.append(end_date)

    where_clause = (
        "WHERE " + " AND ".join(conditions)
        if conditions else ""
    )

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            # =========================
            # ADMIN INFORMATION
            # =========================

            cursor.execute("""
                SELECT
                    id,
                    full_name,
                    email,
                    phone,
                    role,
                    created_at
                FROM users
                WHERE id = %s
                  AND role = 'admin'
            """, (session["user_id"],))

            admin_info = cursor.fetchone()

            if not admin_info:
                return "Admin account not found.", 404

            # =========================
            # COMPLAINT REPORT DATA
            # =========================

            cursor.execute(f"""
                SELECT
                    c.complaint_id,
                    c.subject,
                    COALESCE(a.category, c.category) AS category,
                    COALESCE(a.sentiment, c.sentiment) AS sentiment,
                    COALESCE(a.priority, c.priority) AS priority,
                    COALESCE(
                        d.department_name,
                        c.department
                    ) AS department,
                    c.status,
                    c.created_at,
                    u.full_name AS customer_name

                FROM complaints c

                JOIN users u
                    ON u.id = c.user_id

                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id

                LEFT JOIN departments d
                    ON c.department_id = d.department_id

                {where_clause}

                ORDER BY c.created_at DESC
            """, params)

            complaints = cursor.fetchall()

    finally:
        connection.close()

    # =========================
    # REPORT STATISTICS
    # =========================

    total = len(complaints)

    pending = sum(
        c["status"] == "Pending"
        for c in complaints
    )

    in_progress = sum(
        c["status"] == "In Progress"
        for c in complaints
    )

    resolved = sum(
        c["status"] == "Resolved"
        for c in complaints
    )

    urgent = sum(
        c["priority"] == "Urgent"
        for c in complaints
    )

    resolution_rate = (
        round(resolved / total * 100, 1)
        if total else 0
    )

    return render_template(
        "admin_reports.html",
        admin_info=admin_info,
        complaints=complaints,
        total=total,
        pending=pending,
        in_progress=in_progress,
        resolved=resolved,
        urgent=urgent,
        resolution_rate=resolution_rate,
        status=status,
        priority=priority,
        start_date=start_date,
        end_date=end_date
    )


# =========================
# ADMIN - EXPORT REPORT
# =========================

@app.route("/admin/reports/export")
def admin_export_reports():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "admin":
        return "Access Denied", 403

    status = request.args.get("status", "").strip()
    priority = request.args.get("priority", "").strip()
    start_date = request.args.get("start_date", "").strip()
    end_date = request.args.get("end_date", "").strip()

    if status not in {"", "Pending", "In Progress", "Resolved"}:
        return "Invalid status filter.", 400

    
    if priority not in {"", "Low", "Normal", "Medium", "High", "Urgent"}:
        return "Invalid priority filter.", 400

    try:
        if start_date:
            datetime.strptime(start_date, "%Y-%m-%d")
        if end_date:
            datetime.strptime(end_date, "%Y-%m-%d")
    except ValueError:
        return "Invalid date format.", 400

    if start_date and end_date and start_date > end_date:
        return "Invalid date range.", 400

    conditions = []
    params = []

    if status:
        conditions.append("c.status = %s")
        params.append(status)

    
    if priority:
        conditions.append(
            "COALESCE(a.priority, c.priority) = %s"
        )
        params.append(priority)


    if start_date:
        conditions.append("DATE(c.created_at) >= %s")
        params.append(start_date)

    if end_date:
        conditions.append("DATE(c.created_at) <= %s")
        params.append(end_date)

    where_clause = (
        "WHERE " + " AND ".join(conditions)
        if conditions else ""
    )

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:
            
            cursor.execute(f"""
                SELECT
                    c.complaint_id,
                    u.full_name AS customer_name,
                    c.subject,
                    COALESCE(a.category, c.category) AS category,
                    COALESCE(a.sentiment, c.sentiment) AS sentiment,
                    COALESCE(a.priority, c.priority) AS priority,
                    COALESCE(d.department_name, c.department) AS department,
                    c.status,
                    c.created_at
                FROM complaints c
                JOIN users u
                    ON u.id = c.user_id
                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id
                LEFT JOIN departments d
                    ON c.department_id = d.department_id
                {where_clause}
                ORDER BY c.created_at DESC
            """, params)


            complaints = cursor.fetchall()

    finally:
        connection.close()

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "Complaint ID", "Customer", "Subject",
        "Category", "Sentiment", "Priority",
        "Department", "Status", "Created At"
    ])

    for c in complaints:
        # Prevent spreadsheet formula injection
        def safe(value):
            text = str(value if value is not None else "")
            if text.lstrip().startswith(("=", "+", "-", "@")):
                return "'" + text
            return text

        writer.writerow([
            safe(c["complaint_id"]),
            safe(c["customer_name"]),
            safe(c["subject"]),
            safe(c["category"]),
            safe(c["sentiment"]),
            safe(c["priority"]),
            safe(c["department"]),
            safe(c["status"]),
            safe(c["created_at"])
        ])

    return Response(
        "\ufeff" + output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition":
            "attachment; filename=solvex_reports.csv"
        }
    )


# =========================
# ADMIN - SETTINGS
# =========================

@app.route("/admin/settings", methods=["GET", "POST"])
def admin_settings():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "admin":
        return "Access Denied", 403

    user_id = session["user_id"]
    error = None
    success = None
    admin = None

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT id, full_name, email, phone,
                       password, created_at
                FROM users
                WHERE id = %s
                  AND role = 'admin'
            """, (user_id,))

            account = cursor.fetchone()

            if not account:
                return "Admin account not found.", 404

            if request.method == "POST":

                action = request.form.get("action", "")

                if action == "profile":

                    full_name = request.form.get(
                        "full_name", ""
                    ).strip()

                    email = request.form.get(
                        "email", ""
                    ).strip().lower()

                    phone = request.form.get(
                        "phone", ""
                    ).strip()

                    profile_password = request.form.get(
                        "profile_password", ""
                    )

                    email_changed = (
                        email != account["email"].lower()
                    )

                    if not full_name or not email:
                        error = "Name and email are required."

                    elif "@" not in email:
                        error = "Please enter a valid email address."

                    elif email_changed and not profile_password:
                        error = (
                            "Current password is required "
                            "to change your email."
                        )

                    elif email_changed and not check_password_hash(
                        account["password"],
                        profile_password
                    ):
                        error = "Current password is incorrect."

                    else:
                        cursor.execute("""
                            SELECT id
                            FROM users
                            WHERE email = %s
                              AND id != %s
                        """, (email, user_id))

                        existing = cursor.fetchone()

                        if existing:
                            error = "This email is already registered."

                        else:
                            cursor.execute("""
                                UPDATE users
                                SET full_name = %s,
                                    email = %s,
                                    phone = %s
                                WHERE id = %s
                                  AND role = 'admin'
                            """, (
                                full_name,
                                email,
                                phone,
                                user_id
                            ))

                            connection.commit()

                            session["user_name"] = full_name

                            success = "Profile updated successfully."

                elif action == "password":

                    current_password = request.form.get(
                        "current_password", ""
                    )

                    new_password = request.form.get(
                        "new_password", ""
                    )

                    confirm_password = request.form.get(
                        "confirm_password", ""
                    )

                    if not check_password_hash(
                        account["password"],
                        current_password
                    ):
                        error = "Current password is incorrect."

                    elif len(new_password) < 8:
                        error = (
                            "New password must have "
                            "at least 8 characters."
                        )

                    elif new_password != confirm_password:
                        error = "New passwords do not match."

                    elif new_password == current_password:
                        error = "New password must be different."

                    else:
                        hashed_password = generate_password_hash(
                            new_password
                        )

                        cursor.execute("""
                            UPDATE users
                            SET password = %s
                            WHERE id = %s
                              AND role = 'admin'
                        """, (
                            hashed_password,
                            user_id
                        ))

                        connection.commit()

                        success = "Password changed successfully."

                else:
                    error = "Invalid settings action."

            cursor.execute("""
                SELECT id, full_name, email, phone, created_at
                FROM users
                WHERE id = %s
                  AND role = 'admin'
            """, (user_id,))

            admin = cursor.fetchone()

    finally:
        connection.close()

    if not admin:
        return "Admin account not found.", 404

    return render_template(
        "admin_settings.html",
        admin=admin,
        error=error,
        success=success
    )


# =========================
# EMPLOYEE DASHBOARD
# =========================

@app.route("/employee/dashboard")
def employee_dashboard():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") not in ["employee", "admin"]:
        return "Access Denied", 403

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            
            cursor.execute("""
                SELECT
                    c.*,
                    u.full_name AS customer_name,
                    u.email AS customer_email,
                    COALESCE(a.category, c.category) AS ai_category,
                    COALESCE(a.sentiment, c.sentiment) AS ai_sentiment,
                    COALESCE(a.priority, c.priority) AS ai_priority,
                    COALESCE(d.department_name, c.department) AS assigned_department
                FROM complaints c
                JOIN users u
                    ON c.user_id = u.id
                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id
                LEFT JOIN departments d
                    ON c.department_id = d.department_id
                ORDER BY c.created_at DESC
            """)


            complaints = cursor.fetchall()

            cursor.execute("""
                SELECT id, full_name, email, phone, role
                FROM users
                WHERE id = %s
            """, (session["user_id"],))

            employee_user = cursor.fetchone()

            
            cursor.execute("""
    SELECT COUNT(*) AS total
    FROM complaints
""")




            total_complaints = cursor.fetchone()["total"]

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints
                WHERE status = 'Pending'
            """)

            pending_complaints = cursor.fetchone()["total"]

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints
                WHERE status = 'In Progress'
            """)

            in_progress_complaints = cursor.fetchone()["total"]

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints
                WHERE priority = 'Urgent'
            """)

            urgent_complaints = cursor.fetchone()["total"]

    finally:
        connection.close()

    return render_template(
        "employee_dashboard.html",
        complaints=complaints,
        total_complaints=total_complaints,
        pending_complaints=pending_complaints,
        in_progress_complaints=in_progress_complaints,
        urgent_complaints=urgent_complaints,
        employee_user=employee_user
    )

# =========================
# EMPLOYEE COMPLAINT DETAILS
# =========================

@app.route("/employee/complaint/<complaint_id>")
def employee_complaint(complaint_id):

    if "user_id" not in session:

        return redirect(url_for("login"))

    if session.get("role") not in ["employee", "admin"]:

        return "Access Denied", 403

    connection = get_db_connection()

    try:

        with connection.cursor() as cursor:

            
            sql = """
                SELECT
                    c.*,
                    u.full_name AS customer_name,
                    u.email AS customer_email,
                    u.phone AS customer_phone,
                    COALESCE(a.category, c.category) AS ai_category,
                    COALESCE(a.sentiment, c.sentiment) AS ai_sentiment,
                    COALESCE(a.priority, c.priority) AS ai_priority,
                    COALESCE(d.department_name, c.department) AS assigned_department
                FROM complaints c
                JOIN users u
                    ON c.user_id = u.id
                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id
                LEFT JOIN departments d
                    ON c.department_id = d.department_id
                WHERE c.complaint_id = %s
            """


            cursor.execute(
                sql,
                (complaint_id,)
            )

            complaint = cursor.fetchone()

    finally:

        connection.close()

    if not complaint:

        return "Complaint not found.", 404

    return render_template(
        "employee_complaint.html",
        complaint=complaint
    )
@app.route("/employee/attachment/<complaint_id>")
def employee_download_attachment(complaint_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") not in ["employee", "admin"]:
        return "Access Denied", 403

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT attachment
                FROM complaints
                WHERE complaint_id = %s
            """, (complaint_id,))

            complaint = cursor.fetchone()

    finally:
        connection.close()

    if not complaint or not complaint["attachment"]:
        return "Attachment not found.", 404

    return send_from_directory(
        app.config["UPLOAD_FOLDER"],
        complaint["attachment"],
        as_attachment=True
    )
# =========================
# EMPLOYEE URGENT COMPLAINTS
# =========================

@app.route("/employee/urgent-complaints")
def employee_urgent_complaints():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") not in ["employee", "admin"]:
        return "Access Denied", 403

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT complaints.*,
                       users.full_name AS customer_name,
                       users.email AS customer_email,
                       users.phone AS customer_phone
                FROM complaints
                JOIN users
                    ON complaints.user_id = users.id
                WHERE complaints.priority = 'Urgent'
                ORDER BY complaints.created_at DESC
            """)

            complaints = cursor.fetchall()

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints
                WHERE priority = 'Urgent'
            """)

            urgent_count = cursor.fetchone()["total"]

    finally:
        connection.close()

    return render_template(
        "urgent_complaints.html",
        complaints=complaints,
        urgent_count=urgent_count
    )
# =========================
# UPDATE COMPLAINT
# =========================

@app.route(
    "/employee/complaint/<complaint_id>/update",
    methods=["POST"]
)
def update_employee_complaint(complaint_id):

    if "user_id" not in session:

        return redirect(url_for("login"))

    if session.get("role") not in ["employee", "admin"]:

        return "Access Denied", 403

    status = request.form.get("status")
    resolution = request.form.get("resolution")
    employee_notes = request.form.get("employee_notes")

    allowed_statuses = [
        "Pending",
        "In Progress",
        "Resolved"
    ]

    if status not in allowed_statuses:

        return "Invalid complaint status.", 400

    connection = get_db_connection()

    try:

        with connection.cursor() as cursor:

            # Get complaint and customer information

            cursor.execute("""
                SELECT complaint_id, user_id, subject, status
                FROM complaints
                WHERE complaint_id = %s
            """, (complaint_id,))

            complaint = cursor.fetchone()

            if not complaint:

                return "Complaint not found.", 404

            old_status = complaint["status"]
            customer_id = complaint["user_id"]
            subject = complaint["subject"]

            # Update complaint

            cursor.execute("""
                UPDATE complaints
                SET status = %s,
                    resolution = %s,
                    employee_notes = %s
                WHERE complaint_id = %s
            """, (
                status,
                resolution,
                employee_notes,
                complaint_id
            ))

            # Create notification only when status changes

            if old_status != status:

                if status == "In Progress":

                    title = "Complaint Status Updated"

                    message = (
                        f"Your complaint #{complaint_id} "
                        f"'{subject}' is now In Progress."
                    )

                    notification_type = "info"

                elif status == "Resolved":

                    title = "Complaint Resolved"

                    message = (
                        f"Your complaint #{complaint_id} "
                        f"'{subject}' has been resolved."
                    )

                    notification_type = "success"

                else:

                    title = "Complaint Status Updated"

                    message = (
                        f"Your complaint #{complaint_id} "
                        f"'{subject}' is now Pending."
                    )

                    notification_type = "info"

                # Save notification

                cursor.execute("""
                    INSERT INTO notifications
                    (
                        user_id,
                        complaint_id,
                        title,
                        message,
                        type
                    )
                    VALUES (%s, %s, %s, %s, %s)
                """, (
                    customer_id,
                    complaint_id,
                    title,
                    message,
                    notification_type
                ))

        connection.commit()

    finally:

        connection.close()

    return redirect(
        url_for(
            "employee_complaint",
            complaint_id=complaint_id
        )
    )



# =========================
# CUSTOMER AI INSIGHTS
# =========================

@app.route("/customer/ai-insights")
def customer_ai_insights():

    if "user_id" not in session:
        return redirect(url_for("login"))

    user_id = session["user_id"]

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            # User Information
            cursor.execute("""
                SELECT id, full_name, email, phone, role
                FROM users
                WHERE id = %s
            """, (user_id,))

            user = cursor.fetchone()

            # Total Complaints
            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints
                WHERE user_id = %s
            """, (user_id,))

            total_complaints = cursor.fetchone()["total"]

            # AI Categories
            cursor.execute("""
                SELECT
                    COALESCE(a.category, c.category) AS category,
                    COUNT(*) AS total
                FROM complaints c
                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id
                WHERE c.user_id = %s
                GROUP BY COALESCE(a.category, c.category)
                ORDER BY total DESC
            """, (user_id,))

            categories = cursor.fetchall()

            # AI Sentiment
            cursor.execute("""
                SELECT
                    COALESCE(a.sentiment, c.sentiment) AS sentiment,
                    COUNT(*) AS total
                FROM complaints c
                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id
                WHERE c.user_id = %s
                GROUP BY COALESCE(a.sentiment, c.sentiment)
                ORDER BY total DESC
            """, (user_id,))

            sentiments = cursor.fetchall()

            # AI Priority
            cursor.execute("""
                SELECT
                    COALESCE(a.priority, c.priority) AS priority,
                    COUNT(*) AS total
                FROM complaints c
                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id
                WHERE c.user_id = %s
                GROUP BY COALESCE(a.priority, c.priority)
                ORDER BY total DESC
            """, (user_id,))

            priorities = cursor.fetchall()

    finally:
        connection.close()

    return render_template(
        "ai_insights.html",
        user=user,
        total_complaints=total_complaints,
        categories=categories,
        sentiments=sentiments,
        priorities=priorities
    )

# =========================
# EMPLOYEE AI INSIGHTS
# =========================

@app.route("/employee/ai-insights")
def employee_ai_insights():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") not in ["employee", "admin"]:
        return "Access Denied", 403

    connection = get_db_connection()

    try:

        with connection.cursor() as cursor:

            # =========================
            # TOTAL COMPLAINTS
            # =========================

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints
            """)

            total_complaints = cursor.fetchone()["total"]


            # =========================
            # CATEGORIES
            # =========================

            
            cursor.execute("""
                SELECT
                    COALESCE(a.category, c.category) AS category,
                    COUNT(*) AS total
                FROM complaints c
                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id
                GROUP BY COALESCE(a.category, c.category)
                ORDER BY total DESC
            """)


            categories = cursor.fetchall()


            # =========================
            # SENTIMENT
            # =========================

            
            cursor.execute("""
                SELECT
                    COALESCE(a.sentiment, c.sentiment) AS sentiment,
                    COUNT(*) AS total
                FROM complaints c
                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id
                GROUP BY COALESCE(a.sentiment, c.sentiment)
                ORDER BY total DESC
            """)


            sentiments = cursor.fetchall()


            # =========================
            # PRIORITY
            # =========================

            
            cursor.execute("""
                SELECT
                    COALESCE(a.priority, c.priority) AS priority,
                    COUNT(*) AS total
                FROM complaints c
                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id
                GROUP BY COALESCE(a.priority, c.priority)
                ORDER BY total DESC
            """)


            priorities = cursor.fetchall()


            # =========================
            # DEPARTMENTS
            # =========================

            
            cursor.execute("""
                SELECT
                    COALESCE(d.department_name, c.department, 'Unassigned') AS department,
                    COUNT(*) AS total
                FROM complaints c
                LEFT JOIN departments d
                    ON c.department_id = d.department_id
                GROUP BY COALESCE(d.department_name, c.department, 'Unassigned')
                ORDER BY total DESC
            """)


            departments = cursor.fetchall()


            # =========================
            # STATUS
            # =========================

            cursor.execute("""
                SELECT status, COUNT(*) AS total
                FROM complaints
                GROUP BY status
                ORDER BY total DESC
            """)

            statuses = cursor.fetchall()


            # =========================
            # URGENT COMPLAINTS
            # =========================

            
            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints c
                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id
                WHERE COALESCE(a.priority, c.priority) = 'Urgent'
            """)

            urgent_complaints = cursor.fetchone()["total"]


            # =========================
            # NEGATIVE COMPLAINTS
            # =========================

            
            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints c
                LEFT JOIN complaint_analysis a
                    ON c.id = a.complaint_id
                WHERE COALESCE(a.sentiment, c.sentiment) = 'Negative'
            """)

            negative_complaints = cursor.fetchone()["total"]


            # =========================
            # RESOLVED COMPLAINTS
            # =========================

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM complaints
                WHERE status = 'Resolved'
            """)

            resolved_complaints = cursor.fetchone()["total"]


    finally:

        connection.close()


    return render_template(
        "employee_ai_insights.html",
        total_complaints=total_complaints,
        categories=categories,
        sentiments=sentiments,
        priorities=priorities,
        departments=departments,
        statuses=statuses,
        urgent_complaints=urgent_complaints,
        negative_complaints=negative_complaints,
        resolved_complaints=resolved_complaints
    )
# =========================
# CUSTOMER PROFILE
# =========================

@app.route("/customer/profile", methods=["GET", "POST"])
def customer_profile():

    if "user_id" not in session:
        return redirect(url_for("login"))

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            # Update profile
            if request.method == "POST":

                full_name = request.form.get("full_name")
                phone = request.form.get("phone")

                cursor.execute("""
                    UPDATE users
                    SET full_name = %s,
                        phone = %s
                    WHERE id = %s
                """, (
                    full_name,
                    phone,
                    session["user_id"]
                ))

                connection.commit()

                # Update session name
                session["user_name"] = full_name

                return redirect(url_for("customer_profile"))

            # Get current customer information
            cursor.execute("""
                SELECT id, full_name, email, phone, role
                FROM users
                WHERE id = %s
            """, (session["user_id"],))

            user = cursor.fetchone()

    finally:
        connection.close()

    if not user:
        return "User not found.", 404

    return render_template(
        "customer_profile.html",
        user=user
    )


# =========================
# CUSTOMER SETTINGS
# =========================

@app.route("/customer/settings", methods=["GET", "POST"])
def customer_settings():

    if "user_id" not in session:
        return redirect(url_for("login"))

    message = None
    error = None

    if request.method == "POST":

        current_password = request.form.get("current_password", "")
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")

        connection = get_db_connection()

        try:
            with connection.cursor() as cursor:

                # Get current password
                cursor.execute("""
                    SELECT password
                    FROM users
                    WHERE id = %s
                """, (session["user_id"],))

                user = cursor.fetchone()

                # Check current password
                if not user:
                    error = "User account not found."

                elif not check_password_hash(
                    user["password"], current_password
                ):
                    error = "Current password is incorrect."

                # Check new password
                elif not new_password:
                    error = "Please enter a new password."

                elif new_password != confirm_password:
                    error = "New passwords do not match."

                elif len(new_password) < 6:
                    error = "Password must be at least 6 characters."

                else:

                    # Hash the new password
                    hashed_password = generate_password_hash(new_password)

                    cursor.execute("""
                        UPDATE users
                        SET password = %s
                        WHERE id = %s
                    """, (
                        hashed_password,
                        session["user_id"]
                    ))

                    connection.commit()

                    message = "Password changed successfully."

        finally:
            connection.close()

    return render_template(
        "customer_settings.html",
        message=message,
        error=error
    )

# =========================
# EMPLOYEE PROFILE
# =========================

@app.route("/employee/profile", methods=["GET", "POST"])
def employee_profile():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") not in ["employee", "admin"]:
        return "Access Denied", 403

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            if request.method == "POST":

                full_name = request.form.get("full_name")
                phone = request.form.get("phone")

                cursor.execute("""
                    UPDATE users
                    SET full_name = %s, phone = %s
                    WHERE id = %s
                """, (full_name, phone, session["user_id"]))

                connection.commit()

                session["user_name"] = full_name

                return redirect(url_for("employee_profile"))

            cursor.execute("""
                SELECT id, full_name, email, phone, role, created_at
                FROM users
                WHERE id = %s
            """, (session["user_id"],))

            user = cursor.fetchone()

    finally:
        connection.close()

    if not user:
        return "User not found.", 404

    return render_template(
        "employee_profile.html",
        user=user
    )


# =========================
# EMPLOYEE SETTINGS
# =========================

@app.route("/employee/settings", methods=["GET", "POST"])
def employee_settings():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") not in ["employee", "admin"]:
        return "Access Denied", 403

    message = None
    error = None

    if request.method == "POST":

        current_password = request.form.get("current_password", "")
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")

        connection = get_db_connection()

        try:
            with connection.cursor() as cursor:

                cursor.execute("""
                    SELECT password
                    FROM users
                    WHERE id = %s
                """, (session["user_id"],))

                user = cursor.fetchone()

                password_valid = False

                if user and user.get("password"):

                    stored_password = user["password"]

                    if stored_password.startswith(("scrypt:", "pbkdf2:")):
                        password_valid = check_password_hash(
                            stored_password,
                            current_password
                        )
                    else:
                        # Temporary support for old accounts
                        password_valid = stored_password == current_password

                if not password_valid:
                    error = "Current password is incorrect."

                elif len(new_password) < 6:
                    error = "Password must be at least 6 characters."

                elif new_password != confirm_password:
                    error = "New passwords do not match."

                elif new_password == current_password:
                    error = "New password must be different from your current password."

                else:

                    hashed_password = generate_password_hash(
                        new_password
                    )

                    cursor.execute("""
                        UPDATE users
                        SET password = %s
                        WHERE id = %s
                    """, (
                        hashed_password,
                        session["user_id"]
                    ))

                    connection.commit()

                    message = "Password changed successfully."

        finally:
            connection.close()

    return render_template(
        "employee_settings.html",
        message=message,
        error=error
    )

# =========================
# LOGOUT
# =========================

@app.route("/logout")
def logout():

    session.clear()

    return redirect(url_for("login"))


# =========================
# RUN APPLICATION
# =========================

if __name__ == "__main__":
    app.run(debug=True)