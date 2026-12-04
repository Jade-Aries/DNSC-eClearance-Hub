import os
import json
import smtplib
import urllib.error
import urllib.request
from email.message import EmailMessage
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
import secrets
from pathlib import Path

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

import database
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


def _deliver_email(recipient_email: str, subject: str, text_body: str) -> tuple[bool, str]:
    """Send an email via Brevo HTTPS API when BREVO_API_KEY is configured, else SMTP."""
    brevo_api_key = os.getenv("BREVO_API_KEY", "").strip()
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_port = int(os.getenv("SMTP_PORT", "587").strip() or "587")
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_password = os.getenv("SMTP_PASSWORD", "").replace(" ", "").strip()
    sender_email = (os.getenv("SMTP_FROM") or smtp_user).strip()

    if brevo_api_key:
        if not sender_email:
            return False, "SMTP_FROM is not configured for Brevo sender verification."

        payload = json.dumps({
            "sender": {"name": "DNSC e-Clearance Hub", "email": sender_email},
            "to": [{"email": recipient_email}],
            "subject": subject,
            "textContent": text_body,
        }).encode("utf-8")

        req = urllib.request.Request(
            "https://api.brevo.com/v3/smtp/email",
            data=payload,
            headers={
                "accept": "application/json",
                "api-key": brevo_api_key,
                "content-type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                if 200 <= resp.status < 300:
                    return True, "Sent"
                return False, f"Brevo API returned HTTP {resp.status}"
        except urllib.error.HTTPError as err:
            detail = err.read().decode("utf-8", errors="ignore")
            app.logger.error("Brevo API HTTP error (%s): %s", err.code, detail)
            return False, f"Brevo API error ({err.code}): {detail}"
        except Exception as exc:
            app.logger.exception("Failed to send email via Brevo to %s", recipient_email)
            return False, str(exc)

    if not smtp_host or not smtp_user or not smtp_password:
        return False, "Neither BREVO_API_KEY nor SMTP settings are configured."

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"DNSC e-Clearance Hub <{sender_email}>"
    msg["To"] = recipient_email
    msg.set_content(text_body)

    try:
        if smtp_port == 465:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=15) as server:
                server.login(smtp_user, smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(smtp_user, smtp_password)
                server.send_message(msg)
        return True, "Sent"
    except Exception as exc:
        app.logger.exception("Failed to send SMTP email to %s", recipient_email)
        return False, str(exc)


def send_student_account_email(
    recipient_email: str,
    full_name: str,
    student_id: str,
    program: str,
    year_level: int,
    login_url: str,
) -> tuple[bool, str]:
    """Send an account creation confirmation email to a newly registered student."""
    portal_url = login_url or "https://dnsc-eclearance-hub-8vi3.onrender.com/login"
    body = (
        f"Hello {full_name},\n\n"
        f"Your student portal account on the DNSC e-Clearance Hub has been created by the administrator.\n\n"
        f"Account Details:\n"
        f"- Student ID (Username): {student_id}\n"
        f"- Program: {program}\n"
        f"- Year Level: {year_level}\n"
        f"- Login Portal: {portal_url}\n\n"
        f"Please sign in using your Student ID and the initial password provided by your administrator.\n\n"
        f"Regards,\n"
        f"DNSC e-Clearance Hub Administration"
    )
    return _deliver_email(
        recipient_email=recipient_email,
        subject="DNSC e-Clearance Hub - Your Student Account Has Been Created",
        text_body=body,
    )


def _password_reset_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(app.secret_key, salt="dnsc-password-reset-v1")


def generate_password_reset_token(user_id: int, password_hash: str) -> str:
    """Create a 30-minute signed token that auto-invalidates after password change."""
    payload = {"uid": int(user_id), "ph": (password_hash or "")[-16:]}
    return _password_reset_serializer().dumps(payload)


def verify_password_reset_token(token: str, max_age_seconds: int = 1800) -> dict | None:
    try:
        data = _password_reset_serializer().loads(token, max_age=max_age_seconds)
        if isinstance(data, dict) and "uid" in data and "ph" in data:
            return data
    except (BadSignature, SignatureExpired):
        return None
    return None


def send_password_reset_email(
    recipient_email: str,
    full_name: str,
    username: str,
    reset_url: str,
) -> tuple[bool, str]:
    """Send a password reset link to a student account's registered email."""
    body = (
        f"Hello {full_name},\n\n"
        f"We received a request to reset the password for your DNSC e-Clearance Hub account ({username}).\n\n"
        f"Click the link below to set a new password (valid for 30 minutes):\n"
        f"{reset_url}\n\n"
        f"If you did not request a password reset, you can safely ignore this email—your password will remain unchanged.\n\n"
        f"Regards,\n"
        f"DNSC e-Clearance Hub Administration"
    )
    return _deliver_email(
        recipient_email=recipient_email,
        subject="DNSC e-Clearance Hub - Password Reset Request",
        text_body=body,
    )


# =========================
# ROLE-AWARE TOPBAR NOTIFICATIONS
# =========================

def _format_notif_timestamp(raw_value):
    if not raw_value:
        return "Recently updated"
    text = str(raw_value).strip()
    if len(text) >= 16 and text[4] == "-" and text[7] == "-":
        return text[:16].replace("T", " ")
    return text


def _build_role_notifications():
    role = (session.get("role") or "").strip().lower()
    user_id = session.get("user_id")
    raw_student_id = str(session.get("student_id") or "").strip()
    try:
        student_id = normalize_student_id(raw_student_id) if raw_student_id else ""
    except ValueError:
        student_id = raw_student_id.upper()
    office_id = session.get("office_id")

    if role == "student":
        role_label = "Student"
        user_key = f"student:{student_id or user_id or 'guest'}"
        fallback = [
            {
                "id": "student-status-overview",
                "title": "Clearance status overview",
                "time": "Active term",
                "detail": "Track real-time sign-off progress across Registrar, Library, Accounting, and Student Affairs from your dashboard.",
                "action_url": url_for("student_dashboard"),
                "action_label": "Open Student Dashboard",
            },
            {
                "id": "student-submission-window",
                "title": "Clearance submission & processing window",
                "time": "5 working days",
                "detail": "Submit your clearance request to establish your official 5-working-day office review schedule.",
                "action_url": url_for("student_dashboard"),
                "action_label": "View Submission Status",
            },
            {
                "id": "student-profile-check",
                "title": "Verify student profile details",
                "time": "Account notice",
                "detail": "Confirm that your Student ID, degree program, year level, and DNSC email address are accurate.",
                "action_url": url_for("student_profile"),
                "action_label": "Review Profile",
            },
            {
                "id": "student-support-desk",
                "title": "Help & technical support directory",
                "time": "Support",
                "detail": "Need assistance resolving an office hold or downloading your clearance slip? Visit Help & Support anytime.",
                "action_url": url_for("help_support"),
                "action_label": "Open Help & Support",
            },
        ]
        if not student_id:
            return user_key, role_label, fallback

        conn = None
        cur = None
        try:
            conn = database.get_connection()
            cur = conn.cursor()

            cur.execute("SELECT id, office_name FROM offices ORDER BY id")
            offices = cur.fetchall()
            if not isinstance(offices, list) or not offices:
                return user_key, role_label, fallback

            cur.execute(
                """
                SELECT office_id, status, reason, updated_at
                FROM clearance_records
                WHERE UPPER(TRIM(student_id)) = %s
                """,
                (student_id,),
            )
            rec_rows = cur.fetchall() or []
            rec_map = {
                r[0]: {
                    "status": (r[1] or "PENDING").upper(),
                    "reason": (r[2] or "").strip(),
                    "updated_at": r[3],
                }
                for r in rec_rows
                if isinstance(r, (list, tuple)) and len(r) >= 4
            }

            hold_offices = []
            pending_offices = []
            cleared_count = 0
            latest_office_item = None

            for oid, oname in offices:
                rec = rec_map.get(oid)
                st = rec["status"] if rec else "PENDING"
                if st == "CLEARED":
                    cleared_count += 1
                elif st == "HOLD":
                    hold_offices.append((oname, rec["reason"] if rec else ""))
                else:
                    pending_offices.append(oname)

                if rec and rec.get("updated_at"):
                    if latest_office_item is None or str(rec["updated_at"]) > str(latest_office_item["updated_at"]):
                        latest_office_item = {
                            "office_name": oname,
                            "status": st,
                            "reason": rec["reason"],
                            "updated_at": rec["updated_at"],
                        }

            total_offices = len(offices)
            if hold_offices:
                hold_summary = "; ".join(
                    f"{name} ({rsn})" if rsn else name for name, rsn in hold_offices
                )
                first_notif = {
                    "id": f"student-hold-{student_id}-{'-'.join(n for n, _ in hold_offices)}",
                    "title": f"Action Required: Clearance Hold ({len(hold_offices)} Office{'s' if len(hold_offices) > 1 else ''})",
                    "time": _format_notif_timestamp(latest_office_item["updated_at"]) if latest_office_item else "Active hold",
                    "detail": f"Your clearance has an active HOLD recorded by: {hold_summary}. Please coordinate with the office to resolve this requirement.",
                    "action_url": url_for("student_dashboard"),
                    "action_label": "View Office Remarks",
                }
            elif cleared_count == total_offices and total_offices > 0:
                first_notif = {
                    "id": f"student-cleared-{student_id}",
                    "title": "Clearance Approved Across All Offices",
                    "time": _format_notif_timestamp(latest_office_item["updated_at"]) if latest_office_item else "Completed",
                    "detail": "All participating offices have cleared your record. Your official e-Clearance Slip and QR verification pass are ready.",
                    "action_url": url_for("student_clearance_slip"),
                    "action_label": "Open Clearance Slip",
                }
            else:
                pending_names = ", ".join(pending_offices) if pending_offices else "participating offices"
                first_notif = {
                    "id": f"student-progress-{student_id}-{cleared_count}-{total_offices}",
                    "title": f"Clearance In Progress ({cleared_count}/{total_offices} Offices Cleared)",
                    "time": _format_notif_timestamp(latest_office_item["updated_at"]) if latest_office_item else "In review",
                    "detail": f"Awaiting sign-off from: {pending_names}. Track real-time updates on your Student Dashboard.",
                    "action_url": url_for("student_dashboard"),
                    "action_label": "Track Clearance Progress",
                }

            cur.execute(
                """
                SELECT submitted_on, deadline_on
                FROM clearance_submissions
                WHERE UPPER(TRIM(student_id)) = %s
                """,
                (student_id,),
            )
            sub = cur.fetchone()
            if isinstance(sub, (list, tuple)) and len(sub) >= 2 and sub[0]:
                second_notif = {
                    "id": f"student-submitted-{student_id}-{sub[0]}",
                    "title": "Clearance Application Submitted",
                    "time": f"Logged {sub[0]}",
                    "detail": f"Your clearance request was submitted on {sub[0]}. Target completion deadline: {sub[1]} (5 working days).",
                    "action_url": url_for("student_dashboard"),
                    "action_label": "View Submission Timeline",
                }
            else:
                second_notif = {
                    "id": f"student-submit-prompt-{student_id}",
                    "title": "Submit Clearance Request",
                    "time": "Action pending",
                    "detail": "Click Submit Clearance on your dashboard to lock in your official 5-working-day clearance processing deadline.",
                    "action_url": url_for("student_dashboard"),
                    "action_label": "Go to Student Dashboard",
                }

            if latest_office_item:
                remark_text = latest_office_item["reason"] or "Awaiting office review."
                third_notif = {
                    "id": f"student-latest-{student_id}-{latest_office_item['office_name']}-{latest_office_item['status']}",
                    "title": f"{latest_office_item['office_name']}: {latest_office_item['status'].title()}",
                    "time": _format_notif_timestamp(latest_office_item["updated_at"]),
                    "detail": f"{latest_office_item['office_name']} recorded status {latest_office_item['status']}. Remarks: {remark_text}",
                    "action_url": url_for("student_dashboard"),
                    "action_label": "Inspect Clearance Table",
                }
            else:
                third_notif = fallback[2]

            return user_key, role_label, [first_notif, second_notif, third_notif, fallback[3]]
        except Exception:
            return user_key, role_label, fallback
        finally:
            if cur:
                try:
                    cur.close()
                except Exception:
                    pass
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass

    if role == "staff":
        role_label = "Office Staff"
        user_key = f"staff:{user_id or 'guest'}:{office_id or '0'}"
        fallback = [
            {
                "id": "staff-queue-overview",
                "title": "Office clearance queue ready",
                "time": "Active session",
                "detail": "Review pending student clearance submissions and update office sign-offs from your Staff Dashboard.",
                "action_url": url_for("staff_dashboard"),
                "action_label": "Open Staff Dashboard",
            },
            {
                "id": "staff-hold-guidelines",
                "title": "Document remarks on HOLD records",
                "time": "Office policy",
                "detail": "Provide a clear reason whenever placing or updating a HOLD so students know how to settle their deficiency.",
                "action_url": url_for("staff_dashboard"),
                "action_label": "Review Student Records",
            },
            {
                "id": "staff-audit-notice",
                "title": "Audit trail logging active",
                "time": "System notice",
                "detail": "All clearance approvals and holds are recorded with timestamps for Registrar verification.",
                "action_url": url_for("staff_dashboard"),
                "action_label": "View Office Ledger",
            },
            {
                "id": "staff-support-desk",
                "title": "Help & technical support available",
                "time": "Support",
                "detail": "Need assistance with student records or office access? Contact Help & Support anytime.",
                "action_url": url_for("help_support"),
                "action_label": "Open Help & Support",
            },
        ]
        if not office_id:
            return user_key, role_label, fallback

        conn = None
        cur = None
        try:
            conn = database.get_connection()
            cur = conn.cursor()

            cur.execute("SELECT office_name FROM offices WHERE id = %s", (office_id,))
            office_row = cur.fetchone()
            office_name = office_row[0] if isinstance(office_row, (list, tuple)) and office_row else "Assigned Office"

            cur.execute("SELECT COUNT(*) FROM students WHERE UPPER(student_status) = 'ACTIVE'")
            total_students_row = cur.fetchone()
            total_students = int(total_students_row[0]) if isinstance(total_students_row, (list, tuple)) else 0

            cur.execute(
                """
                SELECT UPPER(status), COUNT(*)
                FROM clearance_records
                WHERE office_id = %s
                GROUP BY UPPER(status)
                """,
                (office_id,),
            )
            counts = {r[0]: int(r[1]) for r in (cur.fetchall() or []) if isinstance(r, (list, tuple)) and len(r) >= 2}
            cleared_count = counts.get("CLEARED", 0)
            hold_count = counts.get("HOLD", 0)
            pending_count = max(0, total_students - cleared_count - hold_count)

            cur.execute(
                """
                SELECT student_id, UPPER(status), reason, updated_at
                FROM clearance_records
                WHERE office_id = %s
                ORDER BY updated_at DESC, id DESC
                LIMIT 1
                """,
                (office_id,),
            )
            latest = cur.fetchone()

            first_notif = {
                "id": f"staff-queue-{office_id}-{pending_count}-{hold_count}-{cleared_count}",
                "title": f"{office_name}: {pending_count} Pending, {hold_count} on Hold",
                "time": "Live queue",
                "detail": f"{office_name} currently has {pending_count} student(s) awaiting review, {hold_count} on HOLD, and {cleared_count} CLEARED out of {total_students} active student(s).",
                "action_url": url_for("staff_dashboard") + "#clearance-records",
                "action_label": "Review Student Queue",
            }

            if hold_count > 0 or pending_count > 0:
                second_notif = {
                    "id": f"staff-priority-{office_id}-{pending_count}-{hold_count}",
                    "title": "Action Required: Pending & Hold Sign-Offs",
                    "time": "Priority review",
                    "detail": f"Process remaining {pending_count} pending submission(s) and verify {hold_count} active hold(s) so students stay on schedule for clearance completion.",
                    "action_url": url_for("staff_dashboard") + "#clearance-records",
                    "action_label": "Filter Pending & Hold",
                }
            else:
                second_notif = {
                    "id": f"staff-clear-{office_id}-{total_students}",
                    "title": f"All {office_name} Records Up to Date",
                    "time": "Completed",
                    "detail": f"All {total_students} active student record(s) in {office_name} have been cleared.",
                    "action_url": url_for("staff_dashboard"),
                    "action_label": "Open Staff Dashboard",
                }

            if isinstance(latest, (list, tuple)) and len(latest) >= 4:
                remark = (latest[2] or "").strip() or "No remarks recorded."
                third_notif = {
                    "id": f"staff-latest-{office_id}-{latest[0]}-{latest[1]}",
                    "title": f"Latest Record: {latest[0]} ({latest[1]})",
                    "time": _format_notif_timestamp(latest[3]),
                    "detail": f"Most recent entry in {office_name} for student {latest[0]} is marked {latest[1]}. Remarks: {remark}",
                    "action_url": url_for("staff_dashboard") + "#clearance-records",
                    "action_label": "Open Clearance Table",
                }
            else:
                third_notif = fallback[2]

            return user_key, role_label, [first_notif, second_notif, third_notif, fallback[3]]
        except Exception:
            return user_key, role_label, fallback
        finally:
            if cur:
                try:
                    cur.close()
                except Exception:
                    pass
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass

    # Default / Administrator role
    role_label = "Administrator"
    user_key = f"admin:{user_id or 'guest'}"
    fallback = [
        {
            "id": "admin-system-overview",
            "title": "Institution-wide clearance active",
            "time": "System status",
            "detail": "Participating offices are active and processing student clearance records across DNSC e-Clearance Hub.",
            "action_url": url_for("admin_clearance"),
            "action_label": "Open Clearance Management",
        },
        {
            "id": "admin-audit-logs",
            "title": "Audit trail monitoring enabled",
            "time": "Governance",
            "detail": "Review chronological clearance sign-offs, hold placements, and account updates in Audit Logs.",
            "action_url": url_for("audit_logs"),
            "action_label": "View Audit Logs",
        },
        {
            "id": "admin-user-management",
            "title": "Account provisioning & office assignments",
            "time": "Administration",
            "detail": "Create student or office staff accounts and verify office mappings under User Management.",
            "action_url": url_for("user_management"),
            "action_label": "Manage Accounts",
        },
        {
            "id": "admin-reports-export",
            "title": "Consolidated Registrar reports available",
            "time": "Reporting",
            "detail": "Export system-wide clearance status and hold summaries in CSV, JSON, or XML format.",
            "action_url": url_for("admin_reports"),
            "action_label": "Open Clearance Reports",
        },
    ]

    conn = None
    cur = None
    try:
        conn = database.get_connection()
        cur = conn.cursor()

        cur.execute("SELECT COUNT(*) FROM offices")
        office_count = int((cur.fetchone() or [0])[0])

        cur.execute("SELECT COUNT(*) FROM students WHERE UPPER(student_status) = 'ACTIVE'")
        student_count = int((cur.fetchone() or [0])[0])

        cur.execute("SELECT UPPER(status), COUNT(*) FROM clearance_records GROUP BY UPPER(status)")
        status_counts = {r[0]: int(r[1]) for r in (cur.fetchall() or []) if isinstance(r, (list, tuple)) and len(r) >= 2}
        total_cleared = status_counts.get("CLEARED", 0)
        total_holds = status_counts.get("HOLD", 0)
        total_pending = status_counts.get("PENDING", 0)

        cur.execute("SELECT COUNT(*) FROM app_users")
        user_count = int((cur.fetchone() or [0])[0])

        cur.execute(
            """
            SELECT action, student_id, created_at
            FROM audit_logs
            ORDER BY id DESC
            LIMIT 1
            """
        )
        latest_audit = cur.fetchone()

        first_notif = {
            "id": f"admin-overview-{total_pending}-{total_holds}-{total_cleared}",
            "title": f"System Overview: {total_pending} Pending, {total_holds} Holds",
            "time": "Live metrics",
            "detail": f"Across {office_count} offices and {student_count} active students: {total_cleared} cleared, {total_pending} pending review, and {total_holds} hold(s).",
            "action_url": url_for("admin_clearance"),
            "action_label": "Open Clearance Management",
        }

        if isinstance(latest_audit, (list, tuple)) and len(latest_audit) >= 3 and latest_audit[0]:
            action_label = str(latest_audit[0]).replace("_", " ").title()
            target_sid = latest_audit[1] or "System"
            second_notif = {
                "id": f"admin-audit-{latest_audit[0]}-{target_sid}-{latest_audit[2]}",
                "title": f"Latest Audit: {action_label}",
                "time": _format_notif_timestamp(latest_audit[2]),
                "detail": f"Recorded event '{action_label}' for {target_sid}. Open Audit Logs to inspect the complete trail.",
                "action_url": url_for("audit_logs"),
                "action_label": "Inspect Audit Logs",
            }
        else:
            second_notif = fallback[1]

        third_notif = {
            "id": f"admin-users-{user_count}-{student_count}",
            "title": f"Directory Synced ({user_count} Accounts, {student_count} Students)",
            "time": "User directory",
            "detail": f"{user_count} portal accounts and {student_count} active student records are synchronized across {office_count} participating offices.",
            "action_url": url_for("user_management"),
            "action_label": "Manage User Accounts",
        }

        return user_key, role_label, [first_notif, second_notif, third_notif, fallback[3]]
    except Exception:
        return user_key, role_label, fallback
    finally:
        if cur:
            try:
                cur.close()
            except Exception:
                pass
        if conn:
            try:
                conn.close()
            except Exception:
                pass


@app.context_processor
def inject_topbar_notifications():
    if "user_id" not in session:
        return {
            "topbar_notif_user_key": "guest",
            "topbar_notif_role_label": "Portal",
            "topbar_notifications": [],
        }
    user_key, role_label, items = _build_role_notifications()
    topbar_avatar_url = None
    if (session.get("role") or "").strip().lower() == "student":
        raw_sid = str(session.get("student_id") or "").strip()
        if raw_sid:
            _conn = None
            try:
                _conn = database.get_connection()
                with _conn.cursor() as _cur:
                    _cur.execute(
                        "SELECT avatar_filename FROM students WHERE UPPER(TRIM(student_id)) = %s",
                        (raw_sid.upper(),),
                    )
                    _row = _cur.fetchone()
                    if _row and _row[0]:
                        _avatar_rel = f"uploads/avatars/{_row[0]}"
                        if (Path(app.static_folder) / _avatar_rel).is_file():
                            topbar_avatar_url = url_for("static", filename=_avatar_rel)
            except Exception:
                topbar_avatar_url = None
            finally:
                if _conn:
                    try:
                        _conn.close()
                    except Exception:
                        pass

    return {
        "topbar_notif_user_key": user_key,
        "topbar_notif_role_label": role_label,
        "topbar_notifications": items,
        "topbar_avatar_url": topbar_avatar_url,
    }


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
# LOGIN & PASSWORD RESET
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


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip()

        if not identifier:
            flash("Please enter your Student ID or registered email address.", "error")
            return render_template("forgot_password.html")

        conn = get_connection()
        cur = conn.cursor()
        try:
            normalized_sid = normalize_student_id(identifier)
            cur.execute(
                """
                SELECT
                    u.id,
                    u.username,
                    u.password_hash,
                    COALESCE(NULLIF(TRIM(s.full_name), ''), TRIM(COALESCE(u.first_name, '') || ' ' || COALESCE(u.last_name, '')), u.username) AS display_name,
                    s.email
                FROM app_users u
                LEFT JOIN students s
                    ON UPPER(TRIM(s.student_id)) = UPPER(TRIM(COALESCE(u.student_id, '')))
                WHERE (
                    UPPER(TRIM(COALESCE(u.student_id, ''))) = %s
                    OR LOWER(u.username) = LOWER(%s)
                    OR LOWER(TRIM(COALESCE(s.email, ''))) = LOWER(%s)
                )
                LIMIT 1
                """,
                (normalized_sid, identifier, identifier),
            )
            account = cur.fetchone()
        finally:
            cur.close()
            conn.close()

        if account and account[4]:
            user_id, username, pw_hash, display_name, recipient_email = account
            token = generate_password_reset_token(user_id, pw_hash)
            reset_url = public_base_url() + url_for("reset_password", token=token)
            send_password_reset_email(
                recipient_email=recipient_email,
                full_name=display_name,
                username=username,
                reset_url=reset_url,
            )

        flash(
            "If an account with a registered email matches your entry, a password reset link has been sent. Please check your inbox (and Spam folder).",
            "success",
        )
        return redirect(url_for("login"))

    return render_template("forgot_password.html")


@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    token_data = verify_password_reset_token(token)
    if not token_data:
        flash("This password reset link is invalid or has expired. Please request a new one.", "error")
        return redirect(url_for("forgot_password"))

    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, username, password_hash, student_id
            FROM app_users
            WHERE id = %s
            """,
            (token_data["uid"],),
        )
        user = cur.fetchone()

        if not user or (user[2] or "")[-16:] != token_data["ph"]:
            flash("This password reset link has already been used or is no longer valid.", "error")
            return redirect(url_for("forgot_password"))

        if request.method == "POST":
            new_password = request.form.get("password", "")
            confirm_password = request.form.get("confirm_password", "")

            if not new_password or not confirm_password:
                flash("Please enter and confirm your new password.", "error")
                return render_template("reset_password.html", token=token, username=user[1])

            if len(new_password) < 8:
                flash("Password must contain at least 8 characters.", "error")
                return render_template("reset_password.html", token=token, username=user[1])

            if new_password != confirm_password:
                flash("Passwords do not match.", "error")
                return render_template("reset_password.html", token=token, username=user[1])

            new_hash = generate_password_hash(new_password, method="pbkdf2:sha256")
            cur.execute(
                "UPDATE app_users SET password_hash = %s WHERE id = %s",
                (new_hash, user[0]),
            )

            try:
                cur.execute(
                    """
                    INSERT INTO audit_logs (actor, action, student_id, reason)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (
                        user[0],
                        "PASSWORD_RESET_COMPLETED",
                        user[3],
                        f"Password reset completed via email link for account {user[1]}.",
                    ),
                )
            except Exception:
                pass

            conn.commit()
            flash("Your password has been reset successfully. Please sign in with your new password.", "success")
            return redirect(url_for("login"))

        return render_template("reset_password.html", token=token, username=user[1])
    finally:
        cur.close()
        conn.close()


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

def resolve_student_avatar_url(avatar_filename: str | None) -> str | None:
    cleaned = (avatar_filename or "").strip()
    if not cleaned:
        return None
    safe_name = Path(cleaned).name
    if safe_name != cleaned or safe_name in ("", ".", ".."):
        return None
    rel_path = f"uploads/avatars/{safe_name}"
    static_root = Path(app.static_folder or "static")
    if (static_root / rel_path).is_file():
        return url_for("static", filename=rel_path)
    return None


def _is_valid_avatar_bytes(header: bytes, ext: str) -> bool:
    if ext == "png":
        return header.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in ("jpg", "jpeg"):
        return header.startswith(b"\xff\xd8\xff")
    if ext == "webp":
        return len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP"
    return False


app.jinja_env.globals["student_avatar_url"] = resolve_student_avatar_url


@app.route("/student/profile", methods=["GET", "POST"])
@require_roles("student")
def student_profile():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "student":
        flash("Access denied.", "error")
        return redirect(url_for("dashboard"))

    student_id = session.get("student_id")
    avatar_dir = Path(app.static_folder) / "uploads" / "avatars"

    if request.method == "POST":
        action = (request.form.get("action") or "upload").strip().lower()
        conn = get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT avatar_filename FROM students WHERE student_id = %s",
                    (student_id,),
                )
                current_row = cur.fetchone()
                if not current_row:
                    flash("Student profile not found.", "error")
                    return redirect(url_for("student_dashboard"))

                old_filename = current_row[0]

                if action == "remove":
                    cur.execute(
                        "UPDATE students SET avatar_filename = NULL WHERE student_id = %s",
                        (student_id,),
                    )
                    try:
                        cur.execute(
                            """
                            INSERT INTO audit_logs (actor, action, student_id, reason)
                            VALUES (%s, %s, %s, %s)
                            """,
                            (
                                session.get("user_id"),
                                "REMOVE_STUDENT_AVATAR",
                                student_id,
                                "Student removed profile avatar.",
                            ),
                        )
                    except Exception:
                        pass
                    conn.commit()
                    if old_filename:
                        old_path = avatar_dir / old_filename
                        if old_path.is_file():
                            old_path.unlink(missing_ok=True)
                    flash("Profile avatar removed.", "success")
                    return redirect(url_for("student_profile"))

                uploaded = request.files.get("avatar")
                if not uploaded or not uploaded.filename:
                    flash("Please choose an image file (PNG, JPG, or WebP) to upload.", "error")
                    return redirect(url_for("student_profile"))

                orig_name = uploaded.filename.strip()
                ext = orig_name.rsplit(".", 1)[-1].lower() if "." in orig_name else ""
                if ext not in ("png", "jpg", "jpeg", "webp"):
                    flash("Invalid file format. Please upload a PNG, JPG, or WebP image.", "error")
                    return redirect(url_for("student_profile"))

                file_bytes = uploaded.read(2 * 1024 * 1024 + 1)
                if not file_bytes:
                    flash("The selected image file is empty.", "error")
                    return redirect(url_for("student_profile"))
                if len(file_bytes) > 2 * 1024 * 1024:
                    flash("Avatar image must be 2 MB or smaller.", "error")
                    return redirect(url_for("student_profile"))
                if not _is_valid_avatar_bytes(file_bytes[:16], ext):
                    flash("Invalid or corrupted image file. Please choose a valid PNG, JPG, or WebP image.", "error")
                    return redirect(url_for("student_profile"))

                avatar_dir.mkdir(parents=True, exist_ok=True)
                safe_sid = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in str(student_id))
                new_filename = f"{safe_sid}_{secrets.token_hex(6)}.{ext}"
                (avatar_dir / new_filename).write_bytes(file_bytes)

                cur.execute(
                    "UPDATE students SET avatar_filename = %s WHERE student_id = %s",
                    (new_filename, student_id),
                )
                try:
                    cur.execute(
                        """
                        INSERT INTO audit_logs (actor, action, student_id, reason)
                        VALUES (%s, %s, %s, %s)
                        """,
                        (
                            session.get("user_id"),
                            "UPDATE_STUDENT_AVATAR",
                            student_id,
                            "Student updated profile avatar.",
                        ),
                    )
                except Exception:
                    pass
                conn.commit()

                if old_filename and old_filename != new_filename:
                    old_path = avatar_dir / old_filename
                    if old_path.is_file():
                        old_path.unlink(missing_ok=True)

                flash("Your profile avatar has been updated.", "success")
                return redirect(url_for("student_profile"))
        except Exception:
            conn.rollback()
            flash("Unable to update your avatar right now. Please try again.", "error")
            return redirect(url_for("student_profile"))
        finally:
            conn.close()

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT student_id, full_name, program, year_level,
                       email, student_status, avatar_filename
                FROM students
                WHERE student_id = %s
            """, (student_id,))
            student = cur.fetchone()
    finally:
        conn.close()

    if not student:
        flash("Student profile not found.", "error")
        return redirect(url_for("student_dashboard"))

    full_name = (student[1] or "").strip()
    name_parts = full_name.split(" ", 1) if full_name else ["Student", ""]
    avatar_url = None
    if student[6]:
        rel_path = f"uploads/avatars/{student[6]}"
        if (Path(app.static_folder) / rel_path).is_file():
            avatar_url = url_for("static", filename=rel_path)

    return render_template(
        "student_profile.html",
        username=session.get("username"),
        student={
            "student_id": student[0],
            "full_name": full_name,
            "first_name": name_parts[0],
            "last_name": name_parts[1] if len(name_parts) > 1 else "",
            "program": student[2],
            "year_level": student[3],
            "email": student[4] or "",
            "student_status": student[5],
            "avatar_url": avatar_url,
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
                "updated_at": clearance["updated_at"] if clearance else None,
                "avatar_filename": item.get("avatar_filename"),
                "avatar_url": item.get("avatar_url") or resolve_student_avatar_url(item.get("avatar_filename")),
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
    for _rec in records:
        if isinstance(_rec, dict) and not _rec.get("avatar_url"):
            _rec["avatar_url"] = resolve_student_avatar_url(_rec.get("avatar_filename"))

    total_students = len(records)

    cleared_count = sum(
        1 for record in records
        if record["status"] == "CLEARED"
    )

    hold_count = sum(
        1 for record in records
        if record["status"] == "HOLD"
    )

    if records:
        _av_conn = None
        try:
            _av_conn = database.get_connection()
            with _av_conn.cursor() as _av_cur:
                _av_cur.execute(
                    "SELECT UPPER(TRIM(student_id)), avatar_filename FROM students WHERE avatar_filename IS NOT NULL AND TRIM(avatar_filename) <> ''"
                )
                _avatar_map = {
                    str(r[0]): (r[1], resolve_student_avatar_url(r[1]))
                    for r in (_av_cur.fetchall() or [])
                    if r and r[0] and r[1]
                }
            for _rec in records:
                if isinstance(_rec, dict):
                    _sid_key = str(_rec.get("student_id") or "").strip().upper()
                    if _sid_key in _avatar_map:
                        _rec["avatar_filename"], _rec["avatar_url"] = _avatar_map[_sid_key]
        except Exception:
            pass
        finally:
            if _av_conn:
                try:
                    _av_conn.close()
                except Exception:
                    pass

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


# =========================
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
            norm_prog = normalize_program(program)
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
                norm_prog,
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

            login_url = f"{public_base_url()}{url_for('login')}"
            email_sent, email_status = send_student_account_email(
                recipient_email=email,
                full_name=full_name,
                student_id=norm_sid,
                program=norm_prog,
                year_level=year_level,
                login_url=login_url,
            )

            if email_sent:
                flash(
                    f"Student account created successfully, and a confirmation email was sent to {email}.",
                    "success"
                )
            else:
                flash(
                    f"Student account created successfully, but the email could not be sent ({email_status}).",
                    "error"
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

def _execute_web_importer(label, func, success_markers):
    """Run an importer function in-process without blocking on terminal input()."""
    import builtins
    import traceback
    from contextlib import redirect_stderr, redirect_stdout
    from io import StringIO

    output_buffer = StringIO()
    original_input = builtins.input

    try:
        builtins.input = lambda prompt="": "IMPORT"
        with redirect_stdout(output_buffer):
            with redirect_stderr(output_buffer):
                func()

        output = output_buffer.getvalue().strip()
        if any(marker in output for marker in success_markers):
            return True, f"{label} completed successfully.", output

        return (
            False,
            f"{label} did not complete. Check the execution log below for details.",
            output,
        )

    except Exception as error:
        output = output_buffer.getvalue().strip()
        err_msg = str(error)
        if "already been imported" in err_msg.lower():
            return (
                False,
                f"{label} skipped: This file has already been imported previously.",
                output or err_msg,
            )
        details = f"{output}\n{err_msg}\n{traceback.format_exc()}".strip()
        return False, f"{label} failed: {err_msg}", details

    finally:
        builtins.input = original_input


def _archive_drop_files(file_paths):
    """Move processed drop_folder files into a timestamped archive directory."""
    import shutil
    from datetime import datetime

    project_dir = os.path.dirname(os.path.abspath(__file__))
    archive_dir = os.path.join(
        project_dir, "archive", datetime.now().strftime("%Y%m%d_%H%M%S")
    )
    os.makedirs(archive_dir, exist_ok=True)

    for path in file_paths:
        if path and os.path.exists(path):
            shutil.move(path, os.path.join(archive_dir, os.path.basename(path)))


def _log_admin_import_audit(actor_id, office_id, action, reason):
    """Record admin import activity in audit_logs."""
    conn = None
    try:
        conn = get_connection()
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO audit_logs (actor, action, office_id, reason)
                VALUES (%s, %s, %s, %s)
                """,
                (actor_id, action, office_id, reason[:500]),
            )
        conn.commit()
    except Exception:
        if conn:
            conn.rollback()
    finally:
        if conn:
            conn.close()


@app.route("/admin/imports")
@require_roles("admin")
def import_management():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "admin":
        flash("Access denied. Admin only.", "error")
        return redirect(url_for("dashboard"))

    import accounting_importer
    import library_importer

    drop_status = {
        "library_ready": (
            os.path.exists(library_importer.LIBRARY_FILE)
            and os.path.exists(library_importer.MANIFEST_FILE)
        ),
        "library_filename": os.path.basename(library_importer.LIBRARY_FILE),
        "accounting_ready": (
            os.path.exists(accounting_importer.ACCOUNTING_FILE)
            and os.path.exists(accounting_importer.MANIFEST_FILE)
        ),
        "accounting_filename": os.path.basename(accounting_importer.ACCOUNTING_FILE),
    }

    recent_runs = []
    conn = None
    try:
        conn = get_connection()
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, source, filename, accepted, rejected, created_at
                FROM import_runs
                ORDER BY created_at DESC, id DESC
                LIMIT 10
                """
            )
            recent_runs = cur.fetchall() or []
    except Exception:
        recent_runs = []
    finally:
        if conn:
            conn.close()

    last_import_output = session.pop("last_import_output", None)
    last_import_title = session.pop("last_import_title", None)

    return render_template(
        "import_management.html",
        username=session.get("username"),
        drop_status=drop_status,
        recent_runs=recent_runs,
        last_import_output=last_import_output,
        last_import_title=last_import_title,
    )


@app.route("/admin/imports/run", methods=["POST"])
@require_roles("admin")
def run_admin_import():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "admin":
        flash("Access denied. Admin only.", "error")
        return redirect(url_for("dashboard"))

    from werkzeug.utils import secure_filename

    target = (request.form.get("target") or "").strip().lower()
    project_dir = os.path.dirname(os.path.abspath(__file__))
    drop_folder = os.path.join(project_dir, "drop_folder")
    os.makedirs(drop_folder, exist_ok=True)

    if target == "registrar":
        import registrar_sync

        success, message, output = _execute_web_importer(
            "Registrar Synchronization",
            registrar_sync.main,
            ["IMPORT COMPLETED", "No new students to import."],
        )
        _log_admin_import_audit(
            session.get("user_id"), 1, "ADMIN_REGISTRAR_SYNC", message
        )
        session["last_import_title"] = "Registrar Synchronization Log"
        session["last_import_output"] = output
        flash(message, "success" if success else "error")
        return redirect(url_for("import_management"))

    if target == "library":
        import library_importer

        data_file = request.files.get("data_file")
        manifest_file = request.files.get("manifest_file")

        orig_lib_file = library_importer.LIBRARY_FILE
        orig_manifest_file = library_importer.MANIFEST_FILE
        active_lib_file = orig_lib_file
        active_manifest_file = orig_manifest_file

        try:
            if data_file and data_file.filename:
                if not manifest_file or not manifest_file.filename:
                    flash(
                        "Please attach both the Library XML file and its .manifest.json file.",
                        "error",
                    )
                    return redirect(url_for("import_management"))

                safe_data_name = secure_filename(data_file.filename)
                if not safe_data_name.lower().endswith(".xml"):
                    flash("Library data file must be an .xml file.", "error")
                    return redirect(url_for("import_management"))

                active_lib_file = os.path.join(drop_folder, safe_data_name)
                active_manifest_file = active_lib_file + ".manifest.json"
                data_file.save(active_lib_file)
                manifest_file.save(active_manifest_file)

            if not os.path.exists(active_lib_file) or not os.path.exists(active_manifest_file):
                flash(
                    "No Library XML and manifest file found in drop_folder. Upload both files or place them in drop_folder first.",
                    "error",
                )
                return redirect(url_for("import_management"))

            library_importer.LIBRARY_FILE = active_lib_file
            library_importer.MANIFEST_FILE = active_manifest_file

            success, message, output = _execute_web_importer(
                "Library XML Import",
                library_importer.run_import,
                ["LIBRARY IMPORT SUCCESSFUL"],
            )

            if success:
                _archive_drop_files([active_lib_file, active_manifest_file])

            _log_admin_import_audit(
                session.get("user_id"), 2, "ADMIN_LIBRARY_IMPORT", message
            )
            session["last_import_title"] = "Library XML Import Log"
            session["last_import_output"] = output
            flash(message, "success" if success else "error")
            return redirect(url_for("import_management"))

        finally:
            library_importer.LIBRARY_FILE = orig_lib_file
            library_importer.MANIFEST_FILE = orig_manifest_file

    if target == "accounting":
        import accounting_importer

        data_file = request.files.get("data_file")
        manifest_file = request.files.get("manifest_file")

        orig_acc_file = accounting_importer.ACCOUNTING_FILE
        orig_manifest_file = accounting_importer.MANIFEST_FILE
        active_acc_file = orig_acc_file
        active_manifest_file = orig_manifest_file

        try:
            if data_file and data_file.filename:
                if not manifest_file or not manifest_file.filename:
                    flash(
                        "Please attach both the Accounting CSV file and its .manifest.json file.",
                        "error",
                    )
                    return redirect(url_for("import_management"))

                safe_data_name = secure_filename(data_file.filename)
                if not safe_data_name.lower().endswith(".csv"):
                    flash("Accounting data file must be a .csv file.", "error")
                    return redirect(url_for("import_management"))

                active_acc_file = os.path.join(drop_folder, safe_data_name)
                active_manifest_file = active_acc_file + ".manifest.json"
                data_file.save(active_acc_file)
                manifest_file.save(active_manifest_file)

            if not os.path.exists(active_acc_file) or not os.path.exists(active_manifest_file):
                flash(
                    "No Accounting CSV and manifest file found in drop_folder. Upload both files or place them in drop_folder first.",
                    "error",
                )
                return redirect(url_for("import_management"))

            accounting_importer.ACCOUNTING_FILE = active_acc_file
            accounting_importer.MANIFEST_FILE = active_manifest_file

            success, message, output = _execute_web_importer(
                "Accounting CSV Import",
                accounting_importer.run_import,
                ["ACCOUNTING IMPORT SUCCESSFUL", "IMPORT COMPLETED"],
            )

            if success:
                _archive_drop_files([active_acc_file, active_manifest_file])

            _log_admin_import_audit(
                session.get("user_id"), 3, "ADMIN_ACCOUNTING_IMPORT", message
            )
            session["last_import_title"] = "Accounting CSV Import Log"
            session["last_import_output"] = output
            flash(message, "success" if success else "error")
            return redirect(url_for("import_management"))

        finally:
            accounting_importer.ACCOUNTING_FILE = orig_acc_file
            accounting_importer.MANIFEST_FILE = orig_manifest_file

    if target == "automation":
        import automation

        success, message, output = _execute_web_importer(
            "Full Automation Pipeline",
            automation.main,
            ["AUTOMATION FINISHED SUCCESSFULLY"],
        )
        _log_admin_import_audit(
            session.get("user_id"), None, "ADMIN_FULL_AUTOMATION", message
        )
        session["last_import_title"] = "Full Automation Pipeline Log"
        session["last_import_output"] = output
        flash(message, "success" if success else "error")
        return redirect(url_for("import_management"))

    flash("Invalid import source selected.", "error")
    return redirect(url_for("import_management"))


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