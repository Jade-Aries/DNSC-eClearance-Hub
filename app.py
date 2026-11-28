import os
import secrets

from flask import send_file

from qr_verification import (
    create_verification_token,
    generate_qr_image,
    verify_verification_token,
    generate_student_clearance_token,
    verify_student_clearance_token,
    get_student_id_from_clearance_token
)

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash
)

from werkzeug.security import (
    check_password_hash,
    generate_password_hash
)

from database import get_connection
from clearance_workflow import evaluate_student_clearance
from hub_api_client import HubAPIClient as _DefaultHubAPIClient
from hub_service import HubService
from normalization import normalize_program, normalize_student_id, normalize_student_status
from security import init_security, require_roles
from dotenv import load_dotenv
from api import api

HubAPIClient = _DefaultHubAPIClient


def _get_hub_service():
    if HubAPIClient is not _DefaultHubAPIClient:
        return HubAPIClient(
            base_url=request.host_url.rstrip("/"),
            session_cookie=request.cookies.get(
                app.config.get("SESSION_COOKIE_NAME", "session")
            ),
        )
    return HubService()


# =========================
# ENVIRONMENT CONFIGURATION
# =========================

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY")

if not app.secret_key:
    raise RuntimeError("FLASK_SECRET_KEY is required.")

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=(
        os.getenv("PUBLIC_BASE_URL", "").strip().lower().startswith("https://")
    )
)

# Register REST API
app.register_blueprint(api)
init_security(app)


def public_base_url():
    configured = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")

    if configured:
        from urllib.parse import urlparse

        hostname = (urlparse(configured).hostname or "").lower()
        if hostname not in ("127.0.0.1", "localhost", "::1"):
            return configured

    return request.host_url.rstrip("/")


# =========================
# QR CLEARANCE VERIFICATION
# =========================

@app.route("/clearance/<int:record_id>/qr")
def clearance_qr(record_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    role = session.get("role")

    if role not in ["admin", "staff", "student"]:
        flash("Access denied.", "error")
        return redirect(url_for("dashboard"))

    office_id = session.get("office_id")

    conn = get_connection()

    try:
        with conn.cursor() as cur:

            if role == "staff":
                cur.execute("""
                    SELECT cr.id
                    FROM clearance_records cr
                    WHERE cr.id = %s
                    AND cr.office_id = %s
                """, (record_id, office_id))

            elif role == "student":
                cur.execute("""
                    SELECT cr.id
                    FROM clearance_records cr
                    WHERE cr.id = %s
                    AND cr.student_id = %s
                """, (record_id, session.get("student_id")))

            else:
                cur.execute("""
                    SELECT cr.id
                    FROM clearance_records cr
                    WHERE cr.id = %s
                """, (record_id,))

            record = cur.fetchone()

    finally:
        conn.close()

    if not record:
        flash("Clearance record not found or access denied.", "error")
        return redirect(url_for("dashboard"))

    token = create_verification_token(record_id)

    verification_url = (
        public_base_url()
        + url_for("verify_clearance", token=token)
    )

    qr_image = generate_qr_image(verification_url)

    return send_file(
        qr_image,
        mimetype="image/png",
        download_name=f"clearance_qr_{record_id}.png"
    )


@app.route("/student/clearance-qr")
def student_clearance_qr():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "student":
        flash("Access denied.", "error")
        return redirect(url_for("dashboard"))

    student_id = session.get("student_id")
    token = generate_student_clearance_token(student_id)
    verification_url = public_base_url() + url_for(
        "verify_student_clearance",
        token=token
    )

    response = send_file(
        generate_qr_image(verification_url),
        mimetype="image/png",
        download_name=f"clearance_{student_id}.png",
        max_age=0
    )
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response



# =========================
# PRINTABLE CLEARANCE SLIP
# =========================

@app.route("/clearance/<int:record_id>/slip")
def clearance_slip(record_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    role = session.get("role")

    if role not in ["admin", "staff", "student"]:
        flash("Access denied.", "error")
        return redirect(url_for("dashboard"))

    office_id = session.get("office_id")

    conn = get_connection()

    try:
        with conn.cursor() as cur:

            if role == "staff":
                cur.execute("""
                    SELECT
                        cr.id,
                        cr.student_id,
                        cr.office_id,
                        cr.status,
                        cr.updated_at,
                        s.full_name,
                        s.program,
                        s.year_level,
                        o.office_name
                    FROM clearance_records cr
                    JOIN students s
                        ON s.student_id = cr.student_id
                    JOIN offices o
                        ON o.id = cr.office_id
                    WHERE cr.id = %s
                    AND cr.office_id = %s
                """, (record_id, office_id))

            elif role == "student":
                cur.execute("""
                    SELECT
                        cr.id,
                        cr.student_id,
                        cr.office_id,
                        cr.status,
                        cr.updated_at,
                        s.full_name,
                        s.program,
                        s.year_level,
                        o.office_name
                    FROM clearance_records cr
                    JOIN students s
                        ON s.student_id = cr.student_id
                    JOIN offices o
                        ON o.id = cr.office_id
                    WHERE cr.id = %s
                    AND cr.student_id = %s
                """, (record_id, session.get("student_id")))

            else:
                cur.execute("""
                    SELECT
                        cr.id,
                        cr.student_id,
                        cr.office_id,
                        cr.status,
                        cr.updated_at,
                        s.full_name,
                        s.program,
                        s.year_level,
                        o.office_name
                    FROM clearance_records cr
                    JOIN students s
                        ON s.student_id = cr.student_id
                    JOIN offices o
                        ON o.id = cr.office_id
                    WHERE cr.id = %s
                """, (record_id,))

            record = cur.fetchone()

    finally:
        conn.close()

    if not record:
        flash("Clearance record not found or access denied.", "error")
        return redirect(url_for("dashboard"))

    (
        clearance_id,
        student_id,
        office_id,
        status,
        updated_at,
        full_name,
        program,
        year_level,
        office_name
    ) = record

    # Ensure the clearance record has a QR verification token.
    create_verification_token(clearance_id)

    student = {
        "student_id": student_id,
        "full_name": full_name,
        "program": program,
        "year_level": year_level
    }

    return render_template(
        "clearance_slip.html",
        record_id=clearance_id,
        student=student,
        office_name=office_name,
        status=status,
        updated_at=updated_at
    )


@app.route("/student/clearance-slip")
def student_clearance_slip():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "student":
        flash("Access denied.", "error")
        return redirect(url_for("dashboard"))

    student_id = session.get("student_id")
    conn = get_connection()

    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    cr.id,
                    cr.office_id,
                    cr.status,
                    cr.reason,
                    cr.updated_at,
                    s.full_name,
                    s.program,
                    s.year_level,
                    o.office_name
                FROM clearance_records cr
                JOIN students s
                    ON s.student_id = cr.student_id
                JOIN offices o
                    ON o.id = cr.office_id
                WHERE cr.student_id = %s
                ORDER BY o.office_name
            """, (student_id,))

            records = cur.fetchall()

    finally:
        conn.close()

    if not records:
        flash("No clearance records are available to print.", "error")
        return redirect(url_for("student_dashboard"))

    clearance_records = [
        {
            "id": record[0],
            "office_id": record[1],
            "status": record[2],
            "reason": record[3],
            "updated_at": record[4],
            "office_name": record[8]
        }
        for record in records
    ]

    student = {
        "student_id": student_id,
        "full_name": records[0][5],
        "program": records[0][6],
        "year_level": records[0][7]
    }

    for record in clearance_records:
        create_verification_token(record["id"])

    return render_template(
        "student_clearance_slip.html",
        student=student,
        records=clearance_records
    )


@app.route("/verify/<token>")
def verify_clearance(token):

    conn = get_connection()

    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    cv.revoked,
                    cv.clearance_record_id,
                    cr.student_id,
                    cr.status,
                    cr.reason,
                    o.office_name,
                    cr.updated_at,
                    s.full_name
                FROM clearance_verifications cv
                JOIN clearance_records cr
                    ON cr.id = cv.clearance_record_id
                JOIN offices o
                    ON o.id = cr.office_id
                JOIN students s
                    ON s.student_id = cr.student_id
                WHERE cv.verification_token = %s
            """, (token,))

            record = cur.fetchone()

    finally:
        conn.close()

    if not record:
        return render_template(
            "verify_clearance.html",
            verified=False,
            message="Invalid verification code."
        )

    (
        revoked,
        record_id,
        student_id,
        status,
        reason,
        office_name,
        updated_at,
        full_name
    ) = record

    if revoked:
        return render_template(
            "verify_clearance.html",
            verified=False,
            message="This verification code has been revoked."
        )

    if not verify_verification_token(token, record_id):
        return render_template(
            "verify_clearance.html",
            verified=False,
            message="This verification code is invalid or expired."
        )

    return render_template(
        "verify_clearance.html",
        verified=True,
        student_id=student_id,
        full_name=full_name,
        status=status,
        reason=reason,
        office_name=office_name,
        updated_at=updated_at
    )


@app.route("/verify/student/<token>")
def verify_student_clearance(token):

    if not token:
        return render_template(
            "verify_clearance.html",
            verified=False,
            message="Invalid verification code."
        )

    conn = get_connection()

    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT student_id, full_name, program, year_level
                FROM students
                WHERE student_id = %s
            """, (get_student_id_from_clearance_token(token),))
            student = cur.fetchone()

            if not student:
                return render_template(
                    "verify_clearance.html",
                    verified=False,
                    message="This verification code is invalid or expired."
                )

            student_id = student[0]

            cur.execute("""
                SELECT
                    o.office_name,
                    cr.status,
                    cr.reason,
                    cr.updated_at
                FROM clearance_records cr
                JOIN offices o
                    ON o.id = cr.office_id
                WHERE cr.student_id = %s
                ORDER BY o.office_name
            """, (student_id,))
            records = cur.fetchall()

    finally:
        conn.close()

    statuses = [record[1] for record in records]
    if "HOLD" in statuses:
        overall_status = "HOLD"
    elif records and all(status == "CLEARED" for status in statuses):
        overall_status = "CLEARED"
    else:
        overall_status = "PENDING"

    return render_template(
        "student_clearance_slip.html",
        student={
            "student_id": student_id,
            "full_name": student[1],
            "program": student[2],
            "year_level": student[3]
        },
        records=[
            {
                "office_name": record[0],
                "status": record[1],
                "reason": record[2],
                "updated_at": record[3]
            }
            for record in records
        ],
        overall_status=overall_status
    )


# =========================
# HOMEPAGE
# =========================

@app.route("/")
def home():

    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
        SELECT id, office_name
        FROM offices
        ORDER BY office_name
    """)

    offices = cur.fetchall()

    cur.close()
    conn.close()

    return render_template(
        "index.html",
        offices=offices
    )


# =========================
# LOGIN
# =========================

@app.route("/help")
def help_support():
    return render_template("help.html")


@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        login_value = request.form.get(
            "login_value",
            request.form.get("username", "")
        ).strip()

        password = request.form.get(
            "password", ""
        )

        if not login_value or not password:

            flash(
                "Please enter your login ID and password.",
                "error"
            )

            return render_template("login.html")

        conn = get_connection()
        cur = conn.cursor()

        normalized_login = normalize_student_id(login_value)
        cur.execute("""
            SELECT
                id,
                username,
                password_hash,
                role,
                student_id,
                office_id
            FROM app_users
            WHERE role = 'student'
            AND (
                UPPER(TRIM(COALESCE(student_id, ''))) = %s
                OR LOWER(username) = LOWER(%s)
            )
        """, (normalized_login, login_value))

        user = cur.fetchone()

        if not user:
            cur.execute("""
                SELECT
                    id,
                    username,
                    password_hash,
                    role,
                    student_id,
                    office_id
                FROM app_users
                WHERE LOWER(username) = LOWER(%s)
                AND role IN ('staff', 'admin')
            """, (login_value,))
            user = cur.fetchone()

        cur.close()
        conn.close()

        if user and check_password_hash(user[2], password):

            session.clear()

            session["user_id"] = user[0]
            session["username"] = user[1]
            session["role"] = user[3]
            session["student_id"] = user[4]
            session["office_id"] = user[5]

            flash(
                "Login successful!",
                "success"
            )

            return redirect(url_for("dashboard"))

        flash(
            "Invalid login ID or password.",
            "error"
        )

    return render_template("login.html")


# =========================
# DASHBOARD ROUTER
# =========================

@app.route("/dashboard")
def dashboard():

    if "user_id" not in session:
        return redirect(url_for("login"))

    role = session.get("role")

    if role == "admin":

        return redirect(
            url_for("admin_dashboard")
        )

    elif role == "student":

        return redirect(
            url_for("student_dashboard")
        )

    elif role == "staff":

        return redirect(
            url_for("staff_dashboard")
        )

    session.clear()

    flash(
        "Invalid account role.",
        "error"
    )

    return redirect(url_for("login"))


# =========================
# ADMIN DASHBOARD
# =========================

@app.route("/admin/dashboard")
@require_roles("admin")
def admin_dashboard():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "admin":
        flash("Access denied.", "error")
        return redirect(url_for("dashboard"))

    # Connect to the Hub REST API using the current login session.
    api_client = _get_hub_service()

    offices_result = api_client.get_offices()
    hold_result = api_client.get_hold_report()

    offices = []
    hold_summary = []
    total_holds = 0

    if offices_result.get("success") and hold_result.get("success"):

        offices = offices_result.get("data", [])
        hold_summary = hold_result.get("data", [])
        total_holds = hold_result.get("total_holds", 0)

    else:
        flash(
            "Unable to retrieve dashboard statistics from the Hub API.",
            "error"
        )

    return render_template(
        "admin_dashboard.html",
        admin_first_name=_resolve_user_first_name(session.get("user_id"), session.get("username"), fallback="Administrator"),
        username=session.get("username"),
        office_count=len(offices),
        total_holds=total_holds,
        hold_summary=hold_summary
    )


# =========================
# ADMIN OFFICE VIEW
# =========================

@app.route("/admin/offices")
@require_roles("admin")
def admin_offices():

    if "user_id" not in session or session.get("role") != "admin":
        flash("Access denied. Admin only.", "error")
        return redirect(url_for("dashboard"))

    api_client = _get_hub_service()
    result = api_client.get_offices()

    if not result.get("success"):
        flash("Unable to retrieve offices.", "error")
        return redirect(url_for("admin_dashboard"))

    return render_template(
        "admin_offices.html",
        username=session.get("username"),
        offices=result.get("data", [])
    )


# =========================
# ADMIN CLEARANCE VIEW
# =========================

@app.route("/admin/clearance")
@require_roles("admin")
def admin_clearance():

    if "user_id" not in session or session.get("role") != "admin":
        flash("Access denied. Admin only.", "error")
        return redirect(url_for("dashboard"))

    api_client = _get_hub_service()
    result = api_client.get_clearance_records()

    if not result.get("success"):
        flash("Unable to retrieve clearance records.", "error")
        return redirect(url_for("admin_dashboard"))

    return render_template(
        "admin_clearance.html",
        username=session.get("username"),
        records=result.get("data", [])
    )


# =========================
# ADMIN REPORT VIEW
# =========================

@app.route("/admin/reports")
@require_roles("admin")
def admin_reports():

    if "user_id" not in session or session.get("role") != "admin":
        flash("Access denied. Admin only.", "error")
        return redirect(url_for("dashboard"))

    api_client = _get_hub_service()
    result = api_client.get_hold_report()

    if not result.get("success"):
        flash("Unable to retrieve clearance reports.", "error")
        return redirect(url_for("admin_dashboard"))

    return render_template(
        "admin_reports.html",
        username=session.get("username"),
        total_holds=result.get("total_holds", 0),
        offices=result.get("data", [])
    )


# =========================
# ADMIN AUDIT LOGS
# =========================

@app.route("/admin/audit-logs")
@require_roles("admin")
def audit_logs():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "admin":
        flash("Access denied. Admin only.", "error")
        return redirect(url_for("dashboard"))

    conn = get_connection()

    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    id,
                    actor,
                    action,
                    student_id,
                    office_id,
                    reason,
                    created_at
                FROM audit_logs
                ORDER BY created_at DESC, id DESC
                LIMIT 200
            """)

            logs = cur.fetchall()

    except Exception:
        app.logger.exception("Failed to retrieve audit logs.")
        flash("Unable to retrieve audit logs.", "error")
        logs = []

    finally:
        conn.close()

    return render_template(
        "audit_logs.html",
        logs=logs
    )


# =========================
# STUDENT DASHBOARD
# =========================

@app.route("/student/profile")
@require_roles("student")
def student_profile():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "student":
        flash("Access denied.", "error")
        return redirect(url_for("dashboard"))

    student_id = session.get("student_id")
    conn = get_connection()

    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT student_id, full_name, program, year_level,
                       email, student_status
                FROM students
                WHERE student_id = %s
            """, (student_id,))
            student = cur.fetchone()

    finally:
        conn.close()

    if not student:
        flash("Student profile not found.", "error")
        return redirect(url_for("student_dashboard"))

    name_parts = student[1].split(" ", 1)
    return render_template(
        "student_profile.html",
        username=session.get("username"),
        student={
            "student_id": student[0],
            "first_name": name_parts[0],
            "last_name": name_parts[1] if len(name_parts) > 1 else "",
            "program": student[2],
            "year_level": student[3],
            "email": student[4],
            "student_status": student[5]
        }
    )

@app.route("/student/dashboard")
@require_roles("student")
def student_dashboard():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "student":
        flash("Access denied.", "error")
        return redirect(url_for("dashboard"))

    student_id = session.get("student_id")

    # Forward the existing Flask login session to the REST API.
    api_client = _get_hub_service()

    student_result = api_client.get_student(student_id)

    if not student_result.get("success"):
        return render_template(
            "student_dashboard.html",
            username=session.get("username"),
            dashboard_error=student_result.get(
                "error",
                student_result.get(
                    "message",
                    "Unable to retrieve student information."
                )
            )
        ), 503

    clearance_result = api_client.get_student_clearance(student_id)

    if not clearance_result.get("success"):
        return render_template(
            "student_dashboard.html",
            username=session.get("username"),
            dashboard_error=clearance_result.get(
                "error",
                clearance_result.get(
                    "message",
                    "Unable to retrieve clearance information."
                )
            )
        ), 503

    student_data = student_result["data"]
    records = clearance_result.get("data", [])

    has_registrar = any(
        (record.get("office_name") or "").strip().lower() == "registrar"
        for record in records
    )
    default_registrar = [] if has_registrar else [
        {
            "id": None,
            "office_name": "Registrar",
            "status": "CLEARED",
            "reason": "Student record verified in the Registrar masterlist.",
            "updated_at": None
        }
    ]
    office_records = default_registrar + [
        {
            "id": record["id"],
            "office_name": record["office_name"],
            "status": record["status"],
            "reason": record["reason"],
            "updated_at": record["updated_at"]
        }
        for record in records
    ]

    required_offices = ["Library", "Accounting", "Student Affairs"]

    recorded_offices = [
        record["office_name"] for record in office_records
    ]

    missing_offices = [
        office for office in required_offices
        if office not in recorded_offices
    ]

    statuses = [
        record["status"]
        for record in office_records
        if record["office_name"] in required_offices
    ]

    if "HOLD" in statuses:
        overall_status = "HOLD"
    elif missing_offices:
        overall_status = "PENDING"
    elif all(status == "CLEARED" for status in statuses):
        overall_status = "CLEARED"
    else:
        overall_status = "PENDING"

    clearance = {
        "success": True,
        "student": {
            "student_id": student_data["student_id"],
            "full_name": student_data["full_name"],
            "student_status": student_data["student_status"]
        },
        "overall_status": overall_status,
        "office_records": office_records,
        "missing_offices": missing_offices,
        "submission": clearance_result.get("submission")
    }

    return render_template(
        "student_dashboard.html",
        username=session.get("username"),
        student_id=student_id,
        clearance=clearance
    )


@app.route("/student/submit-clearance", methods=["POST"])
@require_roles("student")
def submit_clearance():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "student":
        flash("Access denied.", "error")
        return redirect(url_for("dashboard"))

    student_id = session.get("student_id")
    api_client = _get_hub_service()
    result = api_client.submit_clearance(student_id)

    if result.get("success"):
        flash(
            f"Clearance submitted. Your deadline is {result['deadline']}.",
            "success"
        )
    else:
        flash(
            result.get("error", "Unable to submit clearance."),
            "error"
        )

    return redirect(url_for("student_dashboard"))


# =========================
# STAFF DASHBOARD
# =========================

def _resolve_user_first_name(user_id, username, fallback="Admin"):
    """Return the user's first name from app_users, or a readable display name if unset."""
    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("SELECT first_name FROM app_users WHERE id = %s", (user_id,))
        row = cur.fetchone()
        cur.close()
        conn.close()
        if row and row[0] and str(row[0]).strip():
            return str(row[0]).strip().split()[0]
    except Exception:
        pass

    raw = (username or "").strip()
    if raw and not raw.replace("-", "").isdigit():
        for suffix in ("_admin", "_staff", "_2", "_1"):
            if raw.lower().endswith(suffix) and len(raw) > len(suffix):
                raw = raw[: -len(suffix)]
                break
        parts = [p for p in raw.replace("_", " ").replace(".", " ").split() if p]
        if parts and parts[0].lower() not in ("admin", "administrator"):
            return parts[0].capitalize()
    return fallback


def _resolve_staff_first_name(user_id, username):
    """Return the staff member's first name, or a readable display name if unset."""
    return _resolve_user_first_name(user_id, username, fallback="Staff")


@app.route("/staff/dashboard")
@require_roles("staff")
def staff_dashboard():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "staff":
        flash("Access denied.", "error")
        return redirect(url_for("dashboard"))

    office_id = session.get("office_id")

    if not office_id:
        flash("Your staff account is not assigned to an office.", "error")
        return render_template(
            "staff_dashboard.html",
            staff_first_name=_resolve_staff_first_name(session.get("user_id"), session.get("username")),
            username=session.get("username"),
            office_name="Unassigned",
            records=[],
            total_students=0,
            cleared_count=0,
            hold_count=0
        )

    # Forward the existing Flask session to the Hub REST API.
    api_client = _get_hub_service()

    # Retrieve office information through the API.
    offices_result = api_client.get_offices()

    if not offices_result.get("success"):
        flash("Unable to retrieve office information from the Hub API.", "error")
        return redirect(url_for("dashboard"))

    office = next(
        (
            item for item in offices_result.get("data", [])
            if str(item.get("id")) == str(office_id)
        ),
        None
    )

    if not office:
        flash("Office not found.", "error")
        return redirect(url_for("login"))

    office_name = office["office_name"]
    student_search = request.args.get("student_search", "").strip()

    if office_name == "Registrar":
        student_result = api_client.get_students(size=100)
        clearance_result = api_client.get_clearance_records(
            office_id=office_id
        )

        if not student_result.get("success"):
            flash("Unable to retrieve Registrar student records.", "error")
            return redirect(url_for("dashboard"))

        clearance_by_student = {
            item["student_id"]: item
            for item in (
                clearance_result.get("data", [])
                if clearance_result.get("success")
                else []
            )
        }

        records = []
        for item in student_result.get("data", []):
            if student_search:
                searchable = (
                    str(item["student_id"]).lower()
                    + " "
                    + str(item["full_name"]).lower()
                )
                if student_search.lower() not in searchable:
                    continue

            clearance = clearance_by_student.get(item["student_id"])
            records.append({
                "student_id": item["student_id"],
                "full_name": item["full_name"],
                "program": item.get("program"),
                "year_level": item.get("year_level"),
                "status": clearance["status"] if clearance else "PENDING",
                "reason": clearance["reason"] if clearance else "",
                "updated_at": clearance["updated_at"] if clearance else None
            })

    else:
        # Retrieve only this staff member's office records through the API.
        clearance_result = api_client.get_clearance_records(
            office_id=office_id
        )

        if not clearance_result.get("success"):
            flash("Unable to retrieve office clearance records from the Hub API.", "error")
            return redirect(url_for("dashboard"))

        student_result = api_client.get_students(size=100)

        if student_result.get("success"):
            clearance_by_student = {
                item["student_id"]: item
                for item in clearance_result.get("data", [])
            }

            records = []
            for item in student_result.get("data", []):
                if student_search:
                    searchable = (
                        str(item["student_id"]).lower()
                        + " "
                        + str(item["full_name"]).lower()
                    )
                    if student_search.lower() not in searchable:
                        continue

                clearance = clearance_by_student.get(item["student_id"])
                records.append({
                    "student_id": item["student_id"],
                    "full_name": item["full_name"],
                    "program": item.get("program"),
                    "year_level": item.get("year_level"),
                    "status": clearance["status"] if clearance else "PENDING",
                    "reason": clearance["reason"] if clearance else "Awaiting office review.",
                    "updated_at": clearance["updated_at"] if clearance else None
                })
        else:
            records = [
                {
                    "student_id": item["student_id"],
                    "full_name": item["full_name"],
                    "program": item.get("program"),
                    "year_level": item.get("year_level"),
                    "status": item["status"],
                    "reason": item.get("reason"),
                    "updated_at": item.get("updated_at")
                }
                for item in clearance_result.get("data", [])
            ]

            if student_search:
                search_value = student_search.lower()
                records = [
                    record for record in records
                    if search_value in str(record["student_id"]).lower()
                    or search_value in str(record["full_name"]).lower()
                ]

    # Dashboard statistics.
    total_students = len(records)

    cleared_count = sum(
        1 for record in records
        if record["status"] == "CLEARED"
    )

    hold_count = sum(
        1 for record in records
        if record["status"] == "HOLD"
    )

    return render_template(
        "staff_dashboard.html",
        username=session.get("username"),
        office_name=office_name,
        records=records,
        total_students=total_students,
        cleared_count=cleared_count,
        hold_count=hold_count,
        student_search=student_search
    )



# =========================
# STUDENT AFFAIRS MANUAL ENTRY
# =========================

@app.route("/staff/create-manual-clearance", methods=["POST"])
@require_roles("staff")
def create_manual_clearance():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "staff":
        flash("Access denied.", "error")
        return redirect(url_for("dashboard"))

    if str(session.get("office_id")) != "4":
        flash(
            "Manual entry is only available to Student Affairs.",
            "error"
        )
        return redirect(url_for("staff_dashboard"))

    student_id = request.form.get("student_id", "").strip()
    category = request.form.get("category", "").strip()
    status = request.form.get("status", "").strip().upper()
    details = request.form.get("details", "").strip()

    allowed_categories = [
        "Organization Membership",
        "Unreturned Equipment"
    ]

    if not student_id or not category or not details:
        flash("All manual-entry fields are required.", "error")
        return redirect(url_for("staff_dashboard"))

    if category not in allowed_categories:
        flash("Invalid clearance category.", "error")
        return redirect(url_for("staff_dashboard"))

    if status not in ["HOLD", "CLEARED"]:
        flash("Invalid clearance status.", "error")
        return redirect(url_for("staff_dashboard"))

    if len(details) > 900:
        flash("Details must not exceed 900 characters.", "error")
        return redirect(url_for("staff_dashboard"))

    reason = f"{category}: {details}"

    api_client = _get_hub_service()

    if isinstance(api_client, HubService):
        result = api_client.create_clearance(
            student_id=student_id,
            status=status,
            reason=reason,
            office_id=int(session.get("office_id")),
            actor_id=session.get("user_id"),
        )
    else:
        result = api_client.create_clearance(
            student_id=student_id,
            status=status,
            reason=reason
        )

    if result.get("success"):
        flash(
            "Student Affairs clearance record created successfully.",
            "success"
        )
    else:
        flash(
            result.get("error", "Unable to create clearance record."),
            "error"
        )

    return redirect(url_for("staff_dashboard"))


# UPDATE OFFICE CLEARANCE
# =========================

@app.route(
    "/staff/update-clearance",
    methods=["POST"]
)
@require_roles("staff")
def update_clearance():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "staff":

        flash(
            "Access denied.",
            "error"
        )

        return redirect(url_for("dashboard"))

    office_id = session.get("office_id")

    if not office_id:

        flash(
            "Your staff account is not assigned to an office.",
            "error"
        )

        return redirect(
            url_for("staff_dashboard")
        )

    student_id = request.form.get(
        "student_id", ""
    ).strip()

    new_status = request.form.get(
        "status", ""
    ).strip().upper()

    reason = request.form.get(
        "reason", ""
    ).strip()

    # =========================
    # VALIDATION
    # =========================

    if not student_id:

        flash(
            "Student ID is required.",
            "error"
        )

        return redirect(
            url_for("staff_dashboard")
        )

    if new_status not in ["HOLD", "CLEARED"]:

        flash(
            "Invalid clearance status.",
            "error"
        )

        return redirect(
            url_for("staff_dashboard")
        )

    if new_status == "HOLD" and not reason:
        flash(
            "A reason is required when placing a student on HOLD.",
            "error"
        )
        return redirect(url_for("staff_dashboard"))

    conn = get_connection()
    cur = conn.cursor()

    try:

        # =========================
        # VERIFY OFFICE OWNERSHIP
        # =========================

        cur.execute("""
            SELECT
                id,
                status,
                reason
            FROM clearance_records
            WHERE student_id = %s
            AND office_id = %s
        """, (
            student_id,
            office_id
        ))

        record = cur.fetchone()

        if not record:
            cur.execute("""
                INSERT INTO clearance_records (
                    id,
                    student_id,
                    office_id,
                    status,
                    reason,
                    updated_by,
                    updated_at
                )
                VALUES (
                    (SELECT COALESCE(MAX(id), 0) + 1 FROM clearance_records),
                    %s, %s, %s, %s, %s, NOW()
                )
                RETURNING id, status, reason
            """, (
                student_id,
                office_id,
                new_status,
                reason or ("Registrar clearance completed." if new_status == "CLEARED" else ""),
                session.get("user_id")
            ))
            record = cur.fetchone()

            cur.execute("""
                INSERT INTO audit_logs (
                    actor,
                    action,
                    student_id,
                    office_id,
                    reason
                )
                VALUES (%s, %s, %s, %s, %s)
            """, (
                session.get("user_id"),
                "CLEARANCE_STATUS_UPDATED",
                student_id,
                office_id,
                f"Status set to {new_status}. Details: {reason or 'No additional details.'}"
            ))

            conn.commit()
            cur.close()
            conn.close()
            flash("Clearance status updated successfully.", "success")
            return redirect(url_for("staff_dashboard"))

        old_status = record[1]
        old_reason = record[2]

        # =========================
        # VERIFY STAFF USER ID
        # =========================

        cur.execute("""
            SELECT id
            FROM app_users
            WHERE username = %s
            AND role = 'staff'
            AND office_id = %s
        """, (
            session.get("username"),
            office_id
        ))

        staff_user = cur.fetchone()

        if not staff_user:

            cur.close()
            conn.close()

            flash(
                "Staff account verification failed.",
                "error"
            )

            return redirect(
                url_for("staff_dashboard")
            )

        staff_user_id = staff_user[0]

        # =========================
        # REASON HANDLING
        # =========================

        if new_status == "HOLD":

            if not reason:

                cur.close()
                conn.close()

                flash(
                    "A reason is required when placing a student on HOLD.",
                    "error"
                )

                return redirect(
                    url_for("staff_dashboard")
                )

            final_reason = reason

        else:

            if reason:

                final_reason = reason

            else:

                final_reason = "Cleared by office staff."

        # =========================
        # UPDATE CLEARANCE RECORD
        # =========================

        cur.execute("""
            UPDATE clearance_records
            SET
                status = %s,
                reason = %s,
                updated_by = %s,
                updated_at = NOW()
            WHERE student_id = %s
            AND office_id = %s
        """, (
            new_status,
            final_reason,
            staff_user_id,
            student_id,
            office_id
        ))

        # =========================
        # AUDIT LOG
        # =========================

        cur.execute("""
            INSERT INTO audit_logs (
                actor,
                action,
                student_id,
                office_id,
                reason
            )
            VALUES (%s, %s, %s, %s, %s)
        """, (
            staff_user_id,  # FIX: numeric user ID
            "CLEARANCE_STATUS_UPDATED",
            student_id,
            office_id,
            (
                f"Status changed from {old_status} "
                f"to {new_status}. Details: {final_reason}"
            )
        ))

        # =========================
        # EXPLICIT SIGN-OFF AUDIT
        # =========================

        if new_status == "CLEARED" and old_status != "CLEARED":
            cur.execute("""
                INSERT INTO audit_logs (
                    actor,
                    action,
                    student_id,
                    office_id,
                    reason
                )
                VALUES (%s, %s, %s, %s, %s)
            """, (
                staff_user_id,
                "CLEARANCE_SIGNED_OFF",
                student_id,
                office_id,
                f"Office sign-off completed. Previous status: {old_status}. Details: {final_reason}"
            ))

        # =========================
        # COMMIT TRANSACTION
        # =========================

        conn.commit()

        cur.close()
        conn.close()

        flash(
            (
                f"Clearance updated successfully: "
                f"{student_id} is now {new_status}."
            ),
            "success"
        )

        return redirect(
            url_for("staff_dashboard")
        )

    except Exception as e:

        # =========================
        # ROLLBACK ON ERROR
        # =========================

        conn.rollback()

        cur.close()
        conn.close()

        print(
            "CLEARANCE UPDATE ERROR:",
            str(e)
        )

        flash(
            "An error occurred while updating clearance. "
            "No changes were saved.",
            "error"
        )

        return redirect(
            url_for("staff_dashboard")
        )


# =========================
# USER MANAGEMENT
# =========================

@app.route(
    "/admin/users",
    methods=["GET", "POST"]
)
@require_roles("admin")
def user_management():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "admin":

        flash(
            "Access denied. Admin only.",
            "error"
        )

        return redirect(url_for("dashboard"))

    conn = get_connection()
    cur = conn.cursor()

    # =========================
    # GET OFFICES
    # =========================

    cur.execute("""
        SELECT id, office_name
        FROM offices
        ORDER BY office_name
    """)

    offices = cur.fetchall()

    if request.method == "POST":

        account_type = request.form.get(
            "account_type",
            request.form.get("role", "")
        ).strip().lower()

        first_name = request.form.get(
            "first_name", ""
        ).strip()

        last_name = request.form.get(
            "last_name", ""
        ).strip()

        username = request.form.get(
            "username", ""
        ).strip()

        password = request.form.get(
            "password", ""
        )

        confirm_password = request.form.get(
            "confirm_password", ""
        )

        if account_type == "student":
            username = normalize_student_id(request.form.get("student_id", ""))

        # =========================
        # COMMON VALIDATION
        # =========================

        if not all([
            first_name,
            last_name,
            username,
            password,
            confirm_password
        ]):

            flash(
                "Please complete all required information.",
                "error"
            )

            cur.close()
            conn.close()

            return redirect(
                url_for("user_management")
            )

        if password != confirm_password:

            flash(
                "Passwords do not match.",
                "error"
            )

            cur.close()
            conn.close()

            return redirect(
                url_for("user_management")
            )

        if len(password) < 8:

            flash(
                "Password must contain at least 8 characters.",
                "error"
            )

            cur.close()
            conn.close()

            return redirect(
                url_for("user_management")
            )

        # =========================
        # DUPLICATE USERNAME CHECK
        # =========================

        cur.execute("""
            SELECT id
            FROM app_users
            WHERE LOWER(username) = LOWER(%s)
        """, (username,))

        if cur.fetchone():

            flash(
                "Username already exists.",
                "error"
            )

            cur.close()
            conn.close()

            return redirect(
                url_for("user_management")
            )

        password_hash = generate_password_hash(
            password,
            method="pbkdf2:sha256"
        )

        # =========================
        # STUDENT REGISTRATION
        # =========================

        if account_type == "student":

            student_id = normalize_student_id(
                request.form.get("student_id", "")
            )
            username = student_id

            program = request.form.get(
                "program", ""
            ).strip()

            year_level = request.form.get(
                "year_level", ""
            ).strip()

            email = request.form.get(
                "email", ""
            ).strip()

            if not all([
                student_id,
                program,
                year_level,
                email
            ]):

                flash(
                    "Please complete all student information.",
                    "error"
                )

                cur.close()
                conn.close()

                return redirect(
                    url_for("user_management")
                )

            # =========================
            # YEAR LEVEL VALIDATION
            # =========================

            if not year_level.isdigit():

                flash(
                    "Invalid year level.",
                    "error"
                )

                cur.close()
                conn.close()

                return redirect(
                    url_for("user_management")
                )

            year_level = int(year_level)

            if year_level not in [1, 2, 3, 4]:

                flash(
                    "Year level must be between 1 and 4.",
                    "error"
                )

                cur.close()
                conn.close()

                return redirect(
                    url_for("user_management")
                )

            # =========================
            # DUPLICATE STUDENT ID CHECK
            # =========================

            cur.execute("""
                SELECT id
                FROM app_users
                WHERE student_id = %s
            """, (student_id,))

            if cur.fetchone():

                flash(
                    "A student account with this ID already exists.",
                    "error"
                )

                cur.close()
                conn.close()

                return redirect(
                    url_for("user_management")
                )

            # =========================
            # DUPLICATE EMAIL CHECK
            # =========================

            cur.execute("""
                SELECT student_id
                FROM students
                WHERE LOWER(email) = LOWER(%s)
                AND student_id <> %s
                AND email IS NOT NULL
                AND email <> ''
            """, (
                email,
                student_id
            ))

            if cur.fetchone():

                flash(
                    "Email address already exists for another student.",
                    "error"
                )

                cur.close()
                conn.close()

                return redirect(
                    url_for("user_management")
                )

            full_name = f"{first_name} {last_name}"

            # =========================
            # STUDENT MASTERLIST
            # =========================

            norm_sid = normalize_student_id(student_id)
            cur.execute("""
                INSERT INTO students (
                    student_id,
                    full_name,
                    program,
                    year_level,
                    email,
                    student_status
                )
                VALUES (%s, %s, %s, %s, %s, %s)

                ON CONFLICT (student_id)
                DO UPDATE SET
                    full_name = EXCLUDED.full_name,
                    program = EXCLUDED.program,
                    year_level = EXCLUDED.year_level,
                    email = EXCLUDED.email,
                    student_status = 'ACTIVE'
            """, (
                norm_sid,
                full_name,
                normalize_program(program),
                year_level,
                email,
                normalize_student_status("ACTIVE")
            ))

            # =========================
            # CREATE STUDENT LOGIN
            # =========================

            cur.execute("""
                INSERT INTO app_users (
                    username,
                    password_hash,
                    role,
                    student_id,
                    first_name,
                    last_name
                )
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (
                norm_sid,
                password_hash,
                "student",
                norm_sid,
                first_name,
                last_name
            ))

            # =========================
            # INITIALIZE OFFICE CLEARANCE RECORDS (PENDING)
            # =========================

            norm_sid = normalize_student_id(student_id)
            cur.execute("""
                SELECT COALESCE(MAX(id), 0)
                FROM clearance_records
            """)
            next_cr_id = (cur.fetchone()[0] or 0) + 1

            cur.execute("""
                SELECT id
                FROM offices
                ORDER BY id
            """)
            for (oid,) in cur.fetchall():
                cur.execute("""
                    SELECT 1
                    FROM clearance_records
                    WHERE student_id = %s AND office_id = %s
                """, (norm_sid, oid))
                if not cur.fetchone():
                    cur.execute("""
                        INSERT INTO clearance_records (
                            id,
                            student_id,
                            office_id,
                            status,
                            reason,
                            updated_by,
                            updated_at
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
                    """, (
                        next_cr_id,
                        norm_sid,
                        oid,
                        "PENDING",
                        "Awaiting office review.",
                        session.get("user_id"),
                    ))
                    next_cr_id += 1

            conn.commit()

            flash(
                "Student account created successfully!",
                "success"
            )

        # =========================
        # STAFF REGISTRATION
        # =========================

        elif account_type == "staff":

            raw_office_id = request.form.get(
                "office_id", ""
            ).strip()

            if not raw_office_id or not raw_office_id.isdigit():

                flash(
                    "Please select a valid office.",
                    "error"
                )

                cur.close()
                conn.close()

                return redirect(
                    url_for("user_management")
                )

            office_id = int(raw_office_id)

            # =========================
            # VERIFY OFFICE
            # =========================

            cur.execute("""
                SELECT id
                FROM offices
                WHERE id = %s
            """, (office_id,))

            if not cur.fetchone():

                flash(
                    "Invalid office selected.",
                    "error"
                )

                cur.close()
                conn.close()

                return redirect(
                    url_for("user_management")
                )

            # =========================
            # CREATE STAFF ACCOUNT
            # =========================

            cur.execute("""
                INSERT INTO app_users (
                    username,
                    password_hash,
                    role,
                    office_id,
                    first_name,
                    last_name
                )
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (
                username,
                password_hash,
                "staff",
                office_id,
                first_name,
                last_name
            ))

            conn.commit()

            flash(
                "Staff account created successfully!",
                "success"
            )

        else:

            flash(
                "Invalid account type.",
                "error"
            )

        cur.close()
        conn.close()

        return redirect(
            url_for("user_management")
        )

    cur.close()
    conn.close()

    return render_template(
        "user_management.html",
        username=session.get("username"),
        offices=offices
    )


# =========================
# IMPORT MANAGEMENT
# =========================

@app.route("/admin/imports")
@require_roles("admin")
def import_management():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "admin":

        flash(
            "Access denied. Admin only.",
            "error"
        )

        return redirect(
            url_for("dashboard")
        )

    return render_template(
        "import_management.html",
        username=session.get("username")
    )


# =========================
# LOGOUT
# =========================

@app.route("/logout")
def logout():

    session.clear()

    flash(
        "You have been logged out.",
        "success"
    )

    return redirect(
        url_for("login")
    )


# =========================
# RUN APPLICATION
# =========================

if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", "5000")),
        debug=os.getenv("FLASK_DEBUG", "0") == "1"
    )

