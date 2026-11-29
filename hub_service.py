from __future__ import annotations
from pathlib import Path

from datetime import date, datetime
from zoneinfo import ZoneInfo

from database import get_connection
from holiday_service import calculate_deadline
from normalization import (
    normalize_clearance_status,
    normalize_student_id,
)

CLEARANCE_SUBMISSION_WORKING_DAYS = 5




def _resolve_avatar_url(avatar_filename: str | None) -> str | None:
    cleaned = (avatar_filename or "").strip()
    if not cleaned:
        return None
    safe_name = Path(cleaned).name
    if safe_name != cleaned or safe_name in ("", ".", ".."):
        return None
    rel_path = f"uploads/avatars/{safe_name}"
    static_dir = Path(__file__).resolve().parent / "static"
    if (static_dir / rel_path).is_file():
        return f"/static/{rel_path}"
    return None

class HubService:
    """Direct in-process service layer for web routes (eliminates self-HTTP loopback calls)."""

    def get_offices(self) -> dict:
        try:
            with get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT id, office_name FROM offices ORDER BY id")
                    rows = cur.fetchall()
            return {
                "success": True,
                "data": [{"id": r[0], "office_name": r[1]} for r in rows],
            }
        except Exception:
            return {"success": False, "error": "Unable to retrieve offices."}

    def get_hold_report(self) -> dict:
        try:
            with get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT o.id, o.office_name, COUNT(cr.id) AS hold_count
                        FROM offices o
                        LEFT JOIN clearance_records cr
                            ON cr.office_id = o.id AND cr.status = 'HOLD'
                        GROUP BY o.id, o.office_name
                        ORDER BY o.id
                        """
                    )
                    rows = cur.fetchall()
            data = [
                {"office_id": r[0], "office_name": r[1], "hold_count": int(r[2] or 0)}
                for r in rows
            ]
            total_holds = sum(item["hold_count"] for item in data)
            return {"success": True, "total_holds": total_holds, "data": data}
        except Exception:
            return {"success": False, "error": "Unable to retrieve hold report."}

    def get_students(self, page: int = 1, size: int = 20, search: str | None = None) -> dict:
        offset = max(0, (page - 1) * size)
        try:
            with get_connection() as conn:
                with conn.cursor() as cur:
                    if search:
                        like_val = f"%{search}%"
                        cur.execute(
                            """
                            SELECT student_id, full_name, program, year_level, email, student_status, avatar_filename
                            FROM students
                            WHERE student_id ILIKE %s OR full_name ILIKE %s
                            ORDER BY student_id
                            LIMIT %s OFFSET %s
                            """,
                            (like_val, like_val, size, offset),
                        )
                    else:
                        cur.execute(
                            """
                            SELECT student_id, full_name, program, year_level, email, student_status, avatar_filename
                            FROM students
                            ORDER BY student_id
                            LIMIT %s OFFSET %s
                            """,
                            (size, offset),
                        )
                    rows = cur.fetchall()
            return {
                "success": True,
                "data": [
                    {
                        "student_id": r[0],
                        "full_name": r[1],
                        "program": r[2],
                        "year_level": r[3],
                        "email": r[4],
                        "student_status": r[5],
                        "avatar_filename": r[6] if len(r) > 6 else None,
                        "avatar_url": _resolve_avatar_url(r[6] if len(r) > 6 else None),
                    }
                    for r in rows
                ],
            }
        except Exception:
            return {"success": False, "error": "Unable to retrieve student records."}

    def get_student(self, student_id: str) -> dict:
        try:
            sid = normalize_student_id(student_id)
            with get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT student_id, full_name, program, year_level, email, student_status, avatar_filename
                        FROM students
                        WHERE student_id = %s
                        """,
                        (sid,),
                    )
                    row = cur.fetchone()
            if not row:
                return {"success": False, "error": "Student not found."}
            return {
                "success": True,
                "data": {
                    "student_id": row[0],
                    "full_name": row[1],
                    "program": row[2],
                    "year_level": row[3],
                    "email": row[4],
                    "student_status": row[5],
                    "avatar_filename": row[6] if len(row) > 6 else None,
                    "avatar_url": _resolve_avatar_url(row[6] if len(row) > 6 else None),
                },
            }
        except Exception:
            return {"success": False, "error": "Unable to retrieve student information."}

    def get_clearance_records(self, office_id: int | None = None) -> dict:
        try:
            with get_connection() as conn:
                with conn.cursor() as cur:
                    if office_id is not None:
                        cur.execute(
                            """
                            SELECT cr.id, cr.student_id, s.full_name, s.program, s.year_level,
                                   cr.office_id, o.office_name, cr.status, cr.reason, cr.updated_at, s.avatar_filename
                            FROM clearance_records cr
                            JOIN students s ON s.student_id = cr.student_id
                            JOIN offices o ON o.id = cr.office_id
                            WHERE cr.office_id = %s
                            ORDER BY s.full_name, cr.id
                            """,
                            (office_id,),
                        )
                    else:
                        cur.execute(
                            """
                            SELECT cr.id, cr.student_id, s.full_name, s.program, s.year_level,
                                   cr.office_id, o.office_name, cr.status, cr.reason, cr.updated_at, s.avatar_filename
                            FROM clearance_records cr
                            JOIN students s ON s.student_id = cr.student_id
                            JOIN offices o ON o.id = cr.office_id
                            ORDER BY s.full_name, o.office_name
                            """
                        )
                    rows = cur.fetchall()
            return {
                "success": True,
                "data": [
                    {
                        "id": r[0],
                        "student_id": r[1],
                        "full_name": r[2],
                        "program": r[3],
                        "year_level": r[4],
                        "office_id": r[5],
                        "office_name": r[6],
                        "status": r[7],
                        "reason": r[8],
                        "updated_at": str(r[9]) if r[9] is not None else None,
                        "avatar_filename": r[10] if len(r) > 10 else None,
                        "avatar_url": _resolve_avatar_url(r[10] if len(r) > 10 else None),
                    }
                    for r in rows
                ],
            }
        except Exception:
            return {"success": False, "error": "Unable to retrieve clearance records."}

    def get_student_clearance(self, student_id: str) -> dict:
        try:
            sid = normalize_student_id(student_id)
            with get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT cr.id, o.office_name, cr.status, cr.reason, cr.updated_at
                        FROM clearance_records cr
                        JOIN offices o ON o.id = cr.office_id
                        WHERE cr.student_id = %s
                        ORDER BY o.id
                        """,
                        (sid,),
                    )
                    rows = cur.fetchall()

                    cur.execute(
                        """
                        SELECT submitted_on, deadline_on
                        FROM clearance_submissions
                        WHERE student_id = %s
                        """,
                        (sid,),
                    )
                    sub = cur.fetchone()

            submission = None
            if sub:
                submission = {
                    "submitted_on": str(sub[0]),
                    "deadline_on": str(sub[1]),
                }

            return {
                "success": True,
                "data": [
                    {
                        "id": r[0],
                        "office_name": r[1],
                        "status": r[2],
                        "reason": r[3],
                        "updated_at": str(r[4]) if r[4] is not None else None,
                    }
                    for r in rows
                ],
                "submission": submission,
            }
        except Exception:
            return {"success": False, "error": "Unable to retrieve clearance details."}

    def submit_clearance(self, student_id: str) -> dict:
        try:
            sid = normalize_student_id(student_id)
            with get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT student_id FROM students WHERE student_id = %s", (sid,))
                    if not cur.fetchone():
                        return {"success": False, "error": "Student not found."}

                    cur.execute(
                        "SELECT submitted_on, deadline_on FROM clearance_submissions WHERE student_id = %s",
                        (sid,),
                    )
                    existing = cur.fetchone()
                    if existing:
                        return {
                            "success": True,
                            "already_submitted": True,
                            "submitted_on": str(existing[0]),
                            "deadline": str(existing[1]),
                            "working_days": CLEARANCE_SUBMISSION_WORKING_DAYS,
                        }

                    today_ph = datetime.now(ZoneInfo("Asia/Manila")).date()
                    deadline = calculate_deadline(today_ph, CLEARANCE_SUBMISSION_WORKING_DAYS)

                    cur.execute(
                        """
                        INSERT INTO clearance_submissions (student_id, submitted_on, deadline_on)
                        VALUES (%s, %s, %s)
                        ON CONFLICT (student_id) DO NOTHING
                        RETURNING submitted_on, deadline_on
                        """,
                        (sid, today_ph.isoformat(), deadline.isoformat()),
                    )
                    inserted = cur.fetchone()
                conn.commit()

            if inserted:
                return {
                    "success": True,
                    "already_submitted": False,
                    "submitted_on": str(inserted[0]),
                    "deadline": str(inserted[1]),
                    "working_days": CLEARANCE_SUBMISSION_WORKING_DAYS,
                }
            return {
                "success": True,
                "already_submitted": True,
                "submitted_on": today_ph.isoformat(),
                "deadline": deadline.isoformat(),
                "working_days": CLEARANCE_SUBMISSION_WORKING_DAYS,
            }
        except Exception:
            return {
                "success": False,
                "error": "Unable to submit clearance because the holiday service is unavailable.",
            }

    def create_clearance(
        self,
        student_id: str,
        status: str,
        reason: str = "",
        office_id: int | None = None,
        actor_id: int | None = None,
    ) -> dict:
        try:
            sid = normalize_student_id(student_id)
            clean_status = normalize_clearance_status(status)
            clean_reason = (reason or "").strip()

            with get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT student_id FROM students WHERE student_id = %s", (sid,))
                    if not cur.fetchone():
                        return {"success": False, "error": "Student not found."}

                    cur.execute("SELECT id FROM offices WHERE id = %s", (office_id,))
                    if not cur.fetchone():
                        return {"success": False, "error": "Office not found."}

                    cur.execute(
                        "SELECT id FROM clearance_records WHERE student_id = %s AND office_id = %s",
                        (sid, office_id),
                    )
                    if cur.fetchone():
                        return {
                            "success": False,
                            "error": "A clearance record already exists for this student and office.",
                        }

                    cur.execute(
                        """
                        INSERT INTO clearance_records (
                            student_id, office_id, status, reason, updated_by, updated_at
                        )
                        VALUES (%s, %s, %s, %s, %s, NOW())
                        RETURNING id
                        """,
                        (sid, office_id, clean_status, clean_reason or None, actor_id),
                    )
                    record_id = cur.fetchone()[0]

                    cur.execute(
                        """
                        INSERT INTO audit_logs (actor, action, student_id, office_id, reason)
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        (actor_id, "CLEARANCE_RECORD_CREATED", sid, office_id, clean_reason or None),
                    )
                conn.commit()

            return {
                "success": True,
                "data": {
                    "id": record_id,
                    "student_id": sid,
                    "office_id": office_id,
                    "status": clean_status,
                    "reason": clean_reason or None,
                },
            }
        except Exception:
            return {"success": False, "error": "Unable to create clearance record."}
