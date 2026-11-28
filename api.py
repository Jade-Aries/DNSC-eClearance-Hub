import csv
import io
import json
import xml.etree.ElementTree as ET

from datetime import date, datetime
from zoneinfo import ZoneInfo

from flask import Blueprint, Response, current_app, jsonify, request, session

from database import get_connection
from holiday_service import get_public_holidays, calculate_deadline
from qr_verification import verify_verification_token


CLEARANCE_SUBMISSION_WORKING_DAYS = 5
REPORT_OFFICES = {
    "Library": ("library_status", "library_reason"),
    "Accounting": ("accounting_status", "accounting_reason"),
    "Student Affairs": (
        "student_affairs_status",
        "student_affairs_reason"
    )
}
REGISTRAR_REPORT_FIELDS = [
    "student_id",
    "full_name",
    "program",
    "year_level",
    "email",
    "student_status",
    "library_status",
    "library_reason",
    "accounting_status",
    "accounting_reason",
    "student_affairs_status",
    "student_affairs_reason",
    "overall_status"
]

api = Blueprint(
    "api",
    __name__,
    url_prefix="/api/v1"
)


# ============================================================
# API HELPERS
# ============================================================

def api_error(message, status_code):
    return jsonify({
        "success": False,
        "error": message
    }), status_code


def require_login():
    if "user_id" not in session:
        return False

    return True


def require_staff_or_admin():
    if not require_login():
        return False, api_error("Authentication required.", 401)

    if session.get("role") not in ["staff", "admin"]:
        return False, api_error("Access denied.", 403)

    return True, None


def validate_query_params(allowed_fields):
    unknown_fields = set(request.args.keys()) - allowed_fields
    duplicate_fields = any(
        len(request.args.getlist(field)) != 1
        for field in request.args.keys()
    )

    if unknown_fields or duplicate_fields:
        return api_error(
            "Unexpected or duplicate query parameters.",
            400
        )

    return None


# ============================================================
# HEALTH CHECK
# ============================================================

@api.route("/health", methods=["GET"])
def health():

    invalid_query = validate_query_params(set())
    if invalid_query:
        return invalid_query

    try:
        conn = get_connection()
        cur = conn.cursor()

        cur.execute("SELECT 1")

        cur.fetchone()

        cur.close()
        conn.close()

        return jsonify({
            "success": True,
            "status": "healthy",
            "database": "connected"
        }), 200

    except Exception:

        return jsonify({
            "success": False,
            "status": "unhealthy",
            "database": "disconnected"
        }), 500


# ============================================================
# OFFICES
# ============================================================

@api.route("/offices", methods=["GET"])
def get_offices():

    invalid_query = validate_query_params(set())
    if invalid_query:
        return invalid_query

    try:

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

        return jsonify({
            "success": True,
            "count": len(offices),
            "data": [
                {
                    "id": office[0],
                    "office_name": office[1]
                }
                for office in offices
            ]
        }), 200

    except Exception:

        return api_error(
            "Unable to retrieve offices.",
            500
        )


# ============================================================
# STUDENT LIST
# ============================================================

@api.route("/students", methods=["GET"])
def get_students():

    allowed, error_response = require_staff_or_admin()

    if not allowed:
        return error_response

    invalid_query = validate_query_params(
        {"page", "size", "search"}
    )
    if invalid_query:
        return invalid_query

    # Pagination validation

    try:

        page = int(request.args.get("page", 1))
        size = int(request.args.get("size", 20))

    except ValueError:

        return api_error(
            "Page and size must be integers.",
            400
        )

    if page < 1:

        return api_error(
            "Page must be at least 1.",
            400
        )

    if not 1 <= size <= 100:

        return api_error(
            "Size must be between 1 and 100.",
            400
        )

    search = request.args.get(
        "search", ""
    ).strip()

    try:

        conn = get_connection()
        cur = conn.cursor()

        if search:

            search_value = f"%{search}%"

            cur.execute("""
                SELECT
                    student_id,
                    full_name,
                    program,
                    year_level,
                    email,
                    student_status
                FROM students
                WHERE student_id ILIKE %s
                   OR full_name ILIKE %s
                   OR email ILIKE %s
                ORDER BY student_id
                LIMIT %s OFFSET %s
            """, (
                search_value,
                search_value,
                search_value,
                size,
                (page - 1) * size
            ))

        else:

            cur.execute("""
                SELECT
                    student_id,
                    full_name,
                    program,
                    year_level,
                    email,
                    student_status
                FROM students
                ORDER BY student_id
                LIMIT %s OFFSET %s
            """, (
                size,
                (page - 1) * size
            ))

        records = cur.fetchall()

        cur.close()
        conn.close()

        return jsonify({
            "success": True,
            "page": page,
            "size": size,
            "count": len(records),
            "data": [
                {
                    "student_id": row[0],
                    "full_name": row[1],
                    "program": row[2],
                    "year_level": row[3],
                    "email": row[4],
                    "student_status": row[5]
                }
                for row in records
            ]
        }), 200

    except Exception:

        return api_error(
            "Unable to retrieve students.",
            500
        )


# ============================================================
# GET ONE STUDENT
# ============================================================

@api.route("/students/<student_id>", methods=["GET"])
def get_student(student_id):

    if not require_login():

        return api_error(
            "Authentication required.",
            401
        )

    role = session.get("role")

    # Students can only view their own record.

    if role == "student":

        if session.get("student_id") != student_id:

            return api_error(
                "Access denied.",
                403
            )

    elif role not in ["staff", "admin"]:

        return api_error(
            "Access denied.",
            403
        )

    invalid_query = validate_query_params(set())
    if invalid_query:
        return invalid_query

    try:

        conn = get_connection()
        cur = conn.cursor()

        cur.execute("""
            SELECT
                student_id,
                full_name,
                program,
                year_level,
                email,
                student_status
            FROM students
            WHERE student_id = %s
        """, (student_id,))

        record = cur.fetchone()

        cur.close()
        conn.close()

        if not record:

            return api_error(
                "Student not found.",
                404
            )

        return jsonify({
            "success": True,
            "data": {
                "student_id": record[0],
                "full_name": record[1],
                "program": record[2],
                "year_level": record[3],
                "email": record[4],
                "student_status": record[5]
            }
        }), 200

    except Exception:

        return api_error(
            "Unable to retrieve student.",
            500
        )
# ============================================================
# STUDENT CLEARANCE DETAILS
# ============================================================

@api.route("/students/<student_id>/clearance", methods=["GET"])
def get_student_clearance(student_id):

    if not require_login():
        return api_error("Authentication required.", 401)

    role = session.get("role")

    if role == "student":
        if session.get("student_id") != student_id:
            return api_error("Access denied.", 403)

    elif role not in ["staff", "admin"]:
        return api_error("Access denied.", 403)

    invalid_query = validate_query_params(set())
    if invalid_query:
        return invalid_query

    try:
        conn = get_connection()
        cur = conn.cursor()

        cur.execute(
            "SELECT student_id FROM students WHERE student_id = %s",
            (student_id,)
        )
        if not cur.fetchone():
            cur.close()
            conn.close()
            return api_error("Student not found.", 404)

        cur.execute("""
            SELECT
                cr.id,
                cr.student_id,
                cr.office_id,
                o.office_name,
                cr.status,
                cr.reason,
                cr.updated_by,
                cr.updated_at
            FROM clearance_records cr
            JOIN offices o ON cr.office_id = o.id
            WHERE cr.student_id = %s
            ORDER BY o.office_name
        """, (student_id,))

        records = cur.fetchall()

        cur.execute("""
            SELECT submitted_on, deadline_on
            FROM clearance_submissions
            WHERE student_id = %s
        """, (student_id,))
        submission = cur.fetchone()

        cur.close()
        conn.close()

        return jsonify({
            "success": True,
            "student_id": student_id,
            "count": len(records),
            "data": [
                {
                    "id": row[0],
                    "student_id": row[1],
                    "office_id": row[2],
                    "office_name": row[3],
                    "status": row[4],
                    "reason": row[5],
                    "updated_by": row[6],
                    "updated_at": (
                        str(row[7]) if row[7] else None
                    )
                }
                for row in records
            ],
            "submission": (
                {
                    "submitted_on": str(submission[0]),
                    "deadline_on": str(submission[1]),
                    "working_days": CLEARANCE_SUBMISSION_WORKING_DAYS
                }
                if submission
                else None
            )
        }), 200

    except Exception:
        current_app.logger.exception(
            "Failed to retrieve student clearance details."
        )
        return api_error("Unable to retrieve clearance details.", 500)


# ============================================================
# STUDENT CLEARANCE SUBMISSION
# ============================================================

@api.route(
    "/students/<student_id>/submit-clearance",
    methods=["POST"]
)
def submit_student_clearance(student_id):

    if not require_login():
        return api_error("Authentication required.", 401)

    if request.args or request.form or request.get_data():
        return api_error(
            "Clearance submission does not accept request fields.",
            400
        )

    if (
        session.get("role") != "student"
        or session.get("student_id") != student_id
    ):
        return api_error("Access denied.", 403)

    conn = None
    cur = None

    try:
        conn = get_connection()
        cur = conn.cursor()

        cur.execute("""
            SELECT student_id
            FROM students
            WHERE student_id = %s
        """, (student_id,))

        if not cur.fetchone():
            return api_error("Student not found.", 404)

        cur.execute("""
            SELECT submitted_on, deadline_on
            FROM clearance_submissions
            WHERE student_id = %s
        """, (student_id,))
        existing = cur.fetchone()

        if existing:
            return jsonify({
                "success": True,
                "submitted_on": str(existing[0]),
                "deadline": str(existing[1]),
                "working_days": CLEARANCE_SUBMISSION_WORKING_DAYS,
                "already_submitted": True
            }), 200

        cur.close()
        cur = None
        conn.close()
        conn = None

        submitted_on = datetime.now(
            ZoneInfo("Asia/Manila")
        ).date()

        try:
            deadline = calculate_deadline(
                submitted_on,
                CLEARANCE_SUBMISSION_WORKING_DAYS
            )
        except RuntimeError:
            return api_error(
                "Unable to submit clearance because the holiday service is unavailable.",
                503
            )

        conn = get_connection()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO clearance_submissions (
                student_id,
                submitted_on,
                deadline_on
            )
            VALUES (%s, %s, %s)
            ON CONFLICT (student_id) DO NOTHING
            RETURNING submitted_on, deadline_on
        """, (student_id, submitted_on, deadline))

        submission = cur.fetchone()
        already_submitted = submission is None

        if already_submitted:
            cur.execute("""
                SELECT submitted_on, deadline_on
                FROM clearance_submissions
                WHERE student_id = %s
            """, (student_id,))
            submission = cur.fetchone()

        conn.commit()

        return jsonify({
            "success": True,
            "submitted_on": str(submission[0]),
            "deadline": str(submission[1]),
            "working_days": CLEARANCE_SUBMISSION_WORKING_DAYS,
            "already_submitted": already_submitted
        }), 200 if already_submitted else 201

    except Exception:
        if conn:
            conn.rollback()
        current_app.logger.exception(
            "Failed to record clearance submission."
        )
        return api_error(
            "Unable to record clearance submission.",
            500
        )

    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()


# ============================================================
# CLEARANCE RECORDS LIST
# ============================================================

@api.route("/clearance", methods=["GET"])
def get_clearance_records():

    allowed, error_response = require_staff_or_admin()

    if not allowed:
        return error_response

    invalid_query = validate_query_params(
        {"student_id", "office_id", "status"}
    )
    if invalid_query:
        return invalid_query

    student_id = request.args.get("student_id", "").strip()
    office_id = request.args.get("office_id", "").strip()
    status = request.args.get("status", "").strip().upper()

    valid_statuses = ["CLEARED", "HOLD", "PENDING"]

    if status and status not in valid_statuses:
        return api_error(
            "Status must be CLEARED, HOLD, or PENDING.",
            400
        )

    if office_id:
        try:
            office_id = int(office_id)
        except ValueError:
            return api_error("Office ID must be an integer.", 400)

        if office_id < 1:
            return api_error("Invalid office ID.", 400)

    if session.get("role") == "staff":
        staff_office_id = session.get("office_id")

        if not staff_office_id:
            return api_error(
                "Staff account is not assigned to an office.",
                403
            )

        if office_id and office_id != staff_office_id:
            return api_error(
                "You may only access records for your office.",
                403
            )

        office_id = staff_office_id

    try:
        conn = get_connection()
        cur = conn.cursor()

        query = """
            SELECT
                cr.id,
                cr.student_id,
                s.full_name,
                s.program,
                s.year_level,
                cr.office_id,
                o.office_name,
                cr.status,
                cr.reason,
                cr.updated_by,
                cr.updated_at
            FROM clearance_records cr
            JOIN offices o ON cr.office_id = o.id
            JOIN students s ON cr.student_id = s.student_id
            WHERE 1=1
        """

        params = []

        if student_id:
            query += " AND cr.student_id = %s"
            params.append(student_id)

        if office_id:
            query += " AND cr.office_id = %s"
            params.append(office_id)

        if status:
            query += " AND UPPER(cr.status) = %s"
            params.append(status)

        query += " ORDER BY s.full_name, o.office_name"

        cur.execute(query, tuple(params))
        records = cur.fetchall()

        cur.close()
        conn.close()

        return jsonify({
            "success": True,
            "count": len(records),
            "data": [
                {
                    "id": row[0],
                    "student_id": row[1],
                    "full_name": row[2],
                    "program": row[3],
                    "year_level": row[4],
                    "office_id": row[5],
                    "office_name": row[6],
                    "status": row[7],
                    "reason": row[8],
                    "updated_by": row[9],
                    "updated_at": (
                        str(row[10]) if row[10] else None
                    )
                }
                for row in records
            ]
        }), 200

    except Exception:
        return api_error(
            "Unable to retrieve clearance records.",
            500
        )


# ============================================================

# ============================================================
# CREATE CLEARANCE RECORD
# ============================================================

@api.route("/clearance", methods=["POST"])
def create_clearance_api():

    if not require_login():
        return api_error("Authentication required.", 401)

    role = session.get("role")

    if role not in ["staff", "admin"]:
        return api_error("Access denied.", 403)

    invalid_query = validate_query_params(set())
    if invalid_query:
        return invalid_query

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return api_error("A valid JSON body is required.", 400)

    allowed_fields = {"student_id", "status", "reason"}

    if session.get("role") == "admin":
        allowed_fields.add("office_id")

    unexpected_fields = set(data.keys()) - allowed_fields

    if unexpected_fields:
        return api_error("Unexpected fields in request.", 400)

    student_id = str(data.get("student_id", "")).strip()
    status = str(data.get("status", "")).strip().upper()
    reason = str(data.get("reason", "")).strip()

    if not student_id:
        return api_error("Student ID is required.", 400)

    if status not in ["HOLD", "CLEARED"]:
        return api_error("Status must be HOLD or CLEARED.", 400)

    if status == "HOLD" and not reason:
        return api_error("A reason is required for HOLD status.", 400)

    if len(reason) > 1000:
        return api_error("Reason must not exceed 1000 characters.", 400)

    office_id = session.get("office_id")
    user_id = session.get("user_id")

    if role == "staff" and not office_id:
        return api_error("Staff account is not assigned to an office.", 403)

    if role == "admin":
        office_id = data.get("office_id")

        if office_id is None:
            return api_error("Office ID is required for admin.", 400)

        try:
            office_id = int(office_id)
        except (ValueError, TypeError):
            return api_error("Office ID must be an integer.", 400)

    try:
        conn = get_connection()
        cur = conn.cursor()

        cur.execute(
            "SELECT student_id FROM students WHERE student_id = %s",
            (student_id,)
        )

        student = cur.fetchone()

        if not student:
            cur.close()
            conn.close()
            return api_error("Student not found.", 404)

        cur.execute(
            "SELECT id FROM offices WHERE id = %s",
            (office_id,)
        )

        office = cur.fetchone()

        if not office:
            cur.close()
            conn.close()
            return api_error("Office not found.", 404)

        cur.execute(
            """
            SELECT id
            FROM clearance_records
            WHERE student_id = %s AND office_id = %s
            """,
            (student_id, office_id)
        )

        existing = cur.fetchone()

        if existing:
            cur.close()
            conn.close()
            return api_error(
                "A clearance record already exists for this student and office.",
                409
            )

        cur.execute(
            """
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
            RETURNING id
            """,
            (
                student_id,
                office_id,
                status,
                reason or None,
                user_id
            )
        )

        record_id = cur.fetchone()[0]

        # Audit log for clearance record creation
        cur.execute(
            """
            INSERT INTO audit_logs (
                actor,
                action,
                student_id,
                office_id,
                reason
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                user_id,
                "CLEARANCE_RECORD_CREATED",
                student_id,
                office_id,
                f"New clearance record created. Status: {status}. Details: {reason or 'No reason provided.'}"
            )
        )

        conn.commit()

        cur.close()
        conn.close()

        return jsonify({
            "success": True,
            "message": "Clearance record created successfully.",
            "data": {
                "id": record_id,
                "student_id": student_id,
                "office_id": office_id,
                "status": status,
                "reason": reason or None,
                "updated_by": user_id
            }
        }), 201

    except Exception:
        try:
            conn.rollback()
            cur.close()
            conn.close()
        except Exception:
            pass

        return api_error(
            "Unable to create clearance record.",
            500
        )


# UPDATE CLEARANCE RECORD
# ============================================================

@api.route("/clearance/<int:record_id>", methods=["PUT"])
def update_clearance_api(record_id):

    if not require_login():
        return api_error("Authentication required.", 401)

    role = session.get("role")

    if role not in ["staff", "admin"]:
        return api_error("Access denied.", 403)

    invalid_query = validate_query_params(set())
    if invalid_query:
        return invalid_query

    # JSON body validation
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return api_error("Request body must be valid JSON.", 400)

    allowed_fields = {"status", "reason"}

    if not set(data.keys()).issubset(allowed_fields):
        return api_error("Invalid request fields.", 400)

    new_status = data.get("status", "")

    if not isinstance(new_status, str):
        return api_error("Status must be a string.", 400)

    new_status = new_status.strip().upper()

    if new_status not in ["HOLD", "CLEARED"]:
        return api_error(
            "Status must be HOLD or CLEARED.",
            400
        )

    reason = data.get("reason", "")

    if not isinstance(reason, str):
        return api_error("Reason must be a string.", 400)

    reason = reason.strip()

    if new_status == "HOLD" and not reason:
        return api_error(
            "A reason is required when placing a student on HOLD.",
            400
        )

    if len(reason) > 1000:
        return api_error(
            "Reason must not exceed 1000 characters.",
            400
        )

    conn = None
    cur = None

    try:
        conn = get_connection()
        cur = conn.cursor()

        # Verify authenticated account in database
        cur.execute("""
            SELECT id, role, office_id
            FROM app_users
            WHERE id = %s
        """, (session.get("user_id"),))

        user = cur.fetchone()

        if not user:
            conn.rollback()
            return api_error("User account not found.", 401)

        user_id = user[0]
        db_role = user[1]
        user_office_id = user[2]

        if db_role != role:
            conn.rollback()
            return api_error("Account role mismatch.", 403)

        if db_role == "staff" and not user_office_id:
            conn.rollback()
            return api_error(
                "Staff account is not assigned to an office.",
                403
            )

        # Retrieve clearance record
        cur.execute("""
            SELECT
                id,
                student_id,
                office_id,
                status,
                reason
            FROM clearance_records
            WHERE id = %s
        """, (record_id,))

        record = cur.fetchone()

        if not record:
            conn.rollback()
            return api_error("Clearance record not found.", 404)

        old_status = record[3]
        student_id = record[1]
        office_id = record[2]
        old_reason = record[4]

        # Staff may only update their own office records
        if db_role == "staff" and office_id != user_office_id:
            conn.rollback()
            return api_error(
                "You may only update clearance records for your office.",
                403
            )

        # Reason handling
        if new_status == "HOLD":
            final_reason = reason
        elif reason:
            final_reason = reason
        else:
            final_reason = "Cleared by office staff."

        # Update record
        cur.execute("""
            UPDATE clearance_records
            SET
                status = %s,
                reason = %s,
                updated_by = %s,
                updated_at = NOW()
            WHERE id = %s
        """, (
            new_status,
            final_reason,
            user_id,
            record_id
        ))

        # Audit log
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
            user_id,
            "CLEARANCE_STATUS_UPDATED",
            student_id,
            office_id,
            (
                f"Status changed from {old_status} "
                f"to {new_status}. Details: {final_reason}"
            )
        ))

        # Explicit sign-off audit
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
                user_id,
                "CLEARANCE_SIGNED_OFF",
                student_id,
                office_id,
                f"API sign-off completed. Previous status: {old_status}. Details: {final_reason}"
            ))

        conn.commit()

        return jsonify({
            "success": True,
            "message": "Clearance updated successfully.",
            "data": {
                "id": record_id,
                "student_id": student_id,
                "office_id": office_id,
                "old_status": old_status,
                "new_status": new_status,
                "reason": final_reason,
                "updated_by": user_id
            }
        }), 200

    except Exception:
        if conn:
            conn.rollback()

        return api_error(
            "Unable to update clearance record.",
            500
        )

    finally:
        if cur:
            cur.close()

        if conn:
            conn.close()


# ============================================================
# HOLD REPORT API
# ============================================================

@api.route("/reports/holds", methods=["GET"])
def get_holds_report():

    allowed, error_response = require_staff_or_admin()

    if not allowed:
        return error_response

    invalid_query = validate_query_params({"office_id"})
    if invalid_query:
        return invalid_query

    office_id = request.args.get("office_id", "").strip()

    if office_id:
        try:
            office_id = int(office_id)

            if office_id < 1:
                return api_error(
                    "Invalid office_id.",
                    400
                )

        except ValueError:
            return api_error(
                "office_id must be a valid integer.",
                400
            )

    if session.get("role") == "staff":
        staff_office_id = session.get("office_id")

        if not staff_office_id:
            return api_error(
                "Staff account is not assigned to an office.",
                403
            )

        if office_id and office_id != staff_office_id:
            return api_error(
                "You may only access reports for your office.",
                403
            )

        office_id = staff_office_id

    conn = None
    cur = None

    try:
        conn = get_connection()
        cur = conn.cursor()

        query = """
            SELECT
                o.id,
                o.office_name,
                COUNT(cr.id) AS hold_count
            FROM offices o
            LEFT JOIN clearance_records cr
                ON cr.office_id = o.id
                AND UPPER(cr.status) = 'HOLD'
            WHERE 1=1
        """

        params = []

        if office_id:
            query += " AND o.id = %s"
            params.append(office_id)

        query += """
            GROUP BY o.id, o.office_name
            ORDER BY o.office_name
        """

        cur.execute(query, tuple(params))

        office_records = cur.fetchall()

        offices = []

        for record in office_records:
            offices.append({
                "office_id": record[0],
                "office_name": record[1],
                "hold_count": record[2]
            })

        total_holds = sum(
            office["hold_count"]
            for office in offices
        )

        return jsonify({
            "success": True,
            "report": "Student HOLD Summary",
            "total_holds": total_holds,
            "office_count": len(offices),
            "data": offices
        }), 200

    except Exception:
        if conn:
            conn.rollback()

        return api_error(
            "Unable to generate HOLD report.",
            500
        )

    finally:
        if cur:
            cur.close()

        if conn:
            conn.close()


# ============================================================
# REGISTRAR CLEARANCE REPORT EXPORT
# ============================================================

@api.route("/reports/registrar", methods=["GET"])
def export_registrar_report():

    allowed, error_response = require_staff_or_admin()
    if not allowed:
        return error_response

    if set(request.args) - {"format"}:
        return api_error("Unexpected query parameter.", 400)

    formats = request.args.getlist("format")
    if len(formats) > 1:
        return api_error("Specify the report format once.", 400)

    report_format = (formats[0] if formats else "csv").strip().lower()
    if report_format not in {"csv", "json", "xml"}:
        return api_error(
            "format must be csv, json, or xml.",
            400
        )

    conn = None
    cur = None

    try:
        conn = get_connection()
        cur = conn.cursor()

        if session.get("role") == "staff":
            office_id = session.get("office_id")
            if not office_id:
                return api_error(
                    "Staff account is not assigned to an office.",
                    403
                )

            cur.execute("""
                SELECT office_name
                FROM offices
                WHERE id = %s
            """, (office_id,))
            office = cur.fetchone()

            if not office or office[0] != "Registrar":
                return api_error(
                    "Registrar office access is required.",
                    403
                )

        cur.execute("""
            SELECT
                s.student_id,
                s.full_name,
                s.program,
                s.year_level,
                s.email,
                s.student_status,
                o.office_name,
                cr.status,
                cr.reason
            FROM students s
            LEFT JOIN clearance_records cr
                ON cr.student_id = s.student_id
            LEFT JOIN offices o
                ON o.id = cr.office_id
            ORDER BY s.student_id, o.office_name
        """)
        rows = cur.fetchall()

        students_by_id = {}
        for row in rows:
            student_id = row[0]
            student = students_by_id.setdefault(
                student_id,
                {
                    "student_id": student_id,
                    "full_name": row[1],
                    "program": row[2],
                    "year_level": row[3],
                    "email": row[4],
                    "student_status": row[5],
                    "library_status": "PENDING",
                    "library_reason": "",
                    "accounting_status": "PENDING",
                    "accounting_reason": "",
                    "student_affairs_status": "PENDING",
                    "student_affairs_reason": ""
                }
            )

            office_fields = REPORT_OFFICES.get(row[6])
            if not office_fields or not row[7]:
                continue

            status_field, reason_field = office_fields
            status = str(row[7]).upper()
            current_status = student[status_field]

            if status == "HOLD" or current_status == "PENDING":
                student[status_field] = status

            if row[8] and status == "HOLD":
                student[reason_field] = row[8]

        report_students = []
        for student in students_by_id.values():
            office_statuses = [
                student[fields[0]]
                for fields in REPORT_OFFICES.values()
            ]

            if "HOLD" in office_statuses:
                student["overall_status"] = "HOLD"
            elif "PENDING" in office_statuses:
                student["overall_status"] = "PENDING"
            else:
                student["overall_status"] = "CLEARED"

            report_students.append({
                field: student[field]
                for field in REGISTRAR_REPORT_FIELDS
            })

        cur.close()
        cur = None
        conn.close()
        conn = None

        generated_at = datetime.now(
            ZoneInfo("Asia/Manila")
        ).isoformat()

        if report_format == "csv":
            output = io.StringIO(newline="")
            writer = csv.DictWriter(
                output,
                fieldnames=REGISTRAR_REPORT_FIELDS
            )
            writer.writeheader()
            writer.writerows(report_students)
            body = "\ufeff" + output.getvalue()
            mimetype = "text/csv"
        elif report_format == "json":
            body = json.dumps({
                "report_type": "Registrar Clearance Report",
                "generated_at": generated_at,
                "total_records": len(report_students),
                "students": report_students
            }, indent=2, ensure_ascii=False)
            mimetype = "application/json"
        else:
            root = ET.Element("registrar_clearance_report")
            ET.SubElement(root, "generated_at").text = generated_at
            ET.SubElement(root, "total_records").text = str(
                len(report_students)
            )
            student_list = ET.SubElement(root, "students")

            for student in report_students:
                student_element = ET.SubElement(
                    student_list,
                    "student"
                )
                for field in REGISTRAR_REPORT_FIELDS:
                    value = student[field]
                    ET.SubElement(student_element, field).text = (
                        "" if value is None else str(value)
                    )

            body = ET.tostring(
                root,
                encoding="unicode",
                xml_declaration=False
            )
            mimetype = "application/xml"

        return Response(
            body,
            mimetype=mimetype,
            headers={
                "Content-Disposition": (
                    "attachment; "
                    f"filename=registrar-clearance-report.{report_format}"
                )
            }
        )

    except Exception:
        if conn:
            conn.rollback()
        current_app.logger.exception(
            "Failed to generate Registrar clearance report."
        )
        return api_error(
            "Unable to generate Registrar clearance report.",
            500
        )

    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()


# ============================================================
# PHILIPPINE HOLIDAY API
# ============================================================

@api.route("/holidays/<int:year>", methods=["GET"])
def get_holidays_api(year):

    if not require_login():
        return api_error("Authentication required.", 401)

    invalid_query = validate_query_params(set())
    if invalid_query:
        return invalid_query

    if year < 1900 or year > 2100:
        return api_error("Year must be between 1900 and 2100.", 400)

    try:
        holidays = get_public_holidays(year)

        return jsonify({
            "success": True,
            "country": "PH",
            "year": year,
            "count": len(holidays),
            "holidays": [
                holiday.isoformat()
                for holiday in sorted(holidays)
            ]
        }), 200

    except RuntimeError:
        return api_error(
            "Philippine holiday service is temporarily unavailable.",
            503
        )


# ============================================================
# QR VERIFICATION API
# ============================================================

@api.route("/verify/<token>", methods=["GET"])
def verify_clearance_api(token):

    invalid_query = validate_query_params(set())
    if invalid_query:
        return invalid_query

    if not token or len(token) > 128:
        return api_error("Invalid verification token.", 400)

    conn = None
    cur = None

    try:
        conn = get_connection()
        cur = conn.cursor()

        cur.execute("""
            SELECT
                cv.revoked,
                cr.id,
                cr.student_id,
                cr.status,
                cr.updated_at,
                o.office_name
            FROM clearance_verifications cv
            JOIN clearance_records cr
                ON cr.id = cv.clearance_record_id
            JOIN offices o
                ON o.id = cr.office_id
            WHERE cv.verification_token = %s
        """, (token,))

        record = cur.fetchone()

        if not record:
            return api_error("Invalid verification token.", 404)

        if record[0]:
            return api_error("This verification token has been revoked.", 403)

        if not verify_verification_token(token, record[1]):
            return api_error(
                "This verification token is invalid or expired.",
                403
            )

        return jsonify({
            "success": True,
            "verified": True,
            "data": {
                "record_id": record[1],
                "student_id": record[2],
                "status": record[3],
                "updated_at": (
                    str(record[4]) if record[4] else None
                ),
                "office_name": record[5]
            }
        }), 200

    except Exception:
        return api_error("Unable to verify clearance token.", 500)

    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()


# ============================================================
# WORKING-DAY DEADLINE API
# ============================================================

@api.route("/deadline", methods=["POST"])
def calculate_deadline_api():

    allowed, error_response = require_staff_or_admin()

    if not allowed:
        return error_response

    invalid_query = validate_query_params(set())
    if invalid_query:
        return invalid_query

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return api_error("A valid JSON body is required.", 400)

    allowed_fields = {"start_date", "working_days"}

    if set(data.keys()) != allowed_fields:
        return api_error(
            "Only start_date and working_days are required.",
            400
        )

    start_date_value = data.get("start_date")
    working_days = data.get("working_days")

    if not isinstance(start_date_value, str):
        return api_error("start_date must be a YYYY-MM-DD string.", 400)

    try:
        start_date = date.fromisoformat(start_date_value)
    except ValueError:
        return api_error("Invalid start_date. Use YYYY-MM-DD.", 400)

    if isinstance(working_days, bool) or not isinstance(working_days, int):
        return api_error("working_days must be an integer.", 400)

    if working_days < 0 or working_days > 3650:
        return api_error(
            "working_days must be between 0 and 3650.",
            400
        )

    try:
        deadline = calculate_deadline(start_date, working_days)

        return jsonify({
            "success": True,
            "start_date": start_date.isoformat(),
            "working_days": working_days,
            "deadline": deadline.isoformat(),
            "country": "PH",
            "calendar": "Philippine public holidays and weekends excluded"
        }), 200

    except RuntimeError:
        return api_error(
            "Unable to calculate deadline because the holiday service is unavailable.",
            503
        )
