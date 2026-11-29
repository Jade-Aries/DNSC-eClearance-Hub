import os
import re
import sqlite3
from pathlib import Path
from threading import Lock

from dotenv import load_dotenv

from normalization import (
    normalize_clearance_status,
    normalize_program,
    normalize_student_id,
    normalize_student_status,
)

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_DATABASE_PATH = PROJECT_ROOT / "docufiles" / "DNSC_eClearance_Hub.sqlite3"

_LEGACY_TRIGGER_TABLES = (
    "app_users",
    "audit_logs",
    "clearance_records",
    "clearance_verifications",
    "file_imports",
    "import_rejections",
    "import_runs",
)

_initialized_paths = set()
_initialization_lock = Lock()


class SQLiteCursor(sqlite3.Cursor):
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

    def execute(self, sql, parameters=()):
        sql = sql.replace("%s", "?")
        sql = re.sub(r"\bILIKE\b", "LIKE", sql, flags=re.IGNORECASE)
        sql = re.sub(r"\bNOW\(\)", "CURRENT_TIMESTAMP", sql, flags=re.IGNORECASE)
        sql = re.sub(r"::jsonb\b", "", sql, flags=re.IGNORECASE)
        return super().execute(sql, parameters)


class SQLiteConnection(sqlite3.Connection):
    def cursor(self, factory=None):
        return super().cursor(factory or SQLiteCursor)

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()


def _database_path():
    configured_path = os.getenv("SQLITE_DATABASE_PATH")
    path = Path(configured_path) if configured_path else DEFAULT_DATABASE_PATH
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path.resolve(strict=False)


def _existing_tables(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {r[0] for r in rows}


def _needs_schema_rebuild(conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'clearance_records'"
    ).fetchone()
    if row is None or not row[0]:
        return False
    ddl = row[0].upper()
    return "AUTOINCREMENT" not in ddl or "REFERENCES" not in ddl


def _ensure_student_profile_columns(conn: sqlite3.Connection) -> None:
    if "students" not in _existing_tables(conn):
        return
    existing_cols = {
        row[1].lower()
        for row in conn.execute("PRAGMA table_info(students)").fetchall()
    }
    extra_cols = (
        ("phone_number", "TEXT"),
        ("section", "TEXT"),
        ("address", "TEXT"),
        ("emergency_contact_name", "TEXT"),
        ("emergency_contact_phone", "TEXT"),
        ("bio", "TEXT"),
        ("avatar_filename", "TEXT"),
    )
    for col_name, col_type in extra_cols:
        if col_name not in existing_cols:
            conn.execute(f'ALTER TABLE "students" ADD COLUMN "{col_name}" {col_type};')


def _backfill_normalized_values(conn: sqlite3.Connection) -> None:
    tables = _existing_tables(conn)
    if "students" in tables:
        students = conn.execute(
            "SELECT rowid, student_id, program, student_status FROM students"
        ).fetchall()
        for rowid, sid, prog, status in students:
            conn.execute(
                "UPDATE students SET student_id = ?, program = ?, student_status = ? WHERE rowid = ?",
                (
                    normalize_student_id(sid),
                    normalize_program(prog),
                    normalize_student_status(status),
                    rowid,
                ),
            )

    if "clearance_records" in tables:
        records = conn.execute("SELECT id, status FROM clearance_records").fetchall()
        for rec_id, status in records:
            conn.execute(
                "UPDATE clearance_records SET status = ? WHERE id = ?",
                (normalize_clearance_status(status), rec_id),
            )


def _migrate_schema_integrity(conn: sqlite3.Connection) -> None:
    tables = _existing_tables(conn)
    required_legacy = {
        "clearance_verifications",
        "clearance_submissions",
        "clearance_records",
        "audit_logs",
        "app_users",
        "students",
        "offices",
        "file_imports",
        "import_rejections",
        "import_runs",
    }

    conn.execute("PRAGMA foreign_keys = OFF;")
    try:
        conn.execute("BEGIN IMMEDIATE;")

        for table in _LEGACY_TRIGGER_TABLES:
            conn.execute(f'DROP TRIGGER IF EXISTS "{table}_assign_id";')

        if required_legacy.issubset(tables) and _needs_schema_rebuild(conn):
            legacy_tables = (
                "clearance_verifications",
                "clearance_submissions",
                "clearance_records",
                "audit_logs",
                "app_users",
                "students",
                "offices",
                "file_imports",
                "import_rejections",
                "import_runs",
            )
            for tbl in legacy_tables:
                conn.execute(f'ALTER TABLE "{tbl}" RENAME TO "_legacy_{tbl}";')

            conn.executescript(
                """
                CREATE TABLE "offices" (
                    "id" INTEGER PRIMARY KEY AUTOINCREMENT,
                    "office_name" TEXT NOT NULL UNIQUE
                );
                CREATE TABLE "students" (
                    "student_id" TEXT PRIMARY KEY,
                    "full_name" TEXT NOT NULL,
                    "program" TEXT NOT NULL DEFAULT 'UNSPECIFIED',
                    "year_level" INTEGER,
                    "email" TEXT,
                    "student_status" TEXT NOT NULL DEFAULT 'ACTIVE'
                        CHECK ("student_status" IN ('ACTIVE', 'INACTIVE', 'GRADUATED', 'LOA', 'DROPPED')),
                    "created_at" TEXT DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE "app_users" (
                    "id" INTEGER PRIMARY KEY AUTOINCREMENT,
                    "username" TEXT NOT NULL UNIQUE,
                    "password_hash" TEXT NOT NULL,
                    "role" TEXT NOT NULL,
                    "student_id" TEXT NULL REFERENCES "students"("student_id") ON UPDATE CASCADE ON DELETE SET NULL,
                    "office_id" INTEGER NULL REFERENCES "offices"("id") ON UPDATE CASCADE ON DELETE SET NULL,
                    "created_at" TEXT DEFAULT CURRENT_TIMESTAMP,
                    "first_name" TEXT,
                    "last_name" TEXT
                );
                CREATE TABLE "clearance_records" (
                    "id" INTEGER PRIMARY KEY AUTOINCREMENT,
                    "student_id" TEXT NOT NULL REFERENCES "students"("student_id") ON UPDATE CASCADE ON DELETE CASCADE,
                    "office_id" INTEGER NOT NULL REFERENCES "offices"("id") ON UPDATE CASCADE ON DELETE RESTRICT,
                    "status" TEXT NOT NULL CHECK ("status" IN ('PENDING', 'CLEARED', 'HOLD')),
                    "reason" TEXT,
                    "updated_by" INTEGER NULL REFERENCES "app_users"("id") ON UPDATE CASCADE ON DELETE SET NULL,
                    "updated_at" TEXT DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE ("student_id", "office_id")
                );
                CREATE TABLE "clearance_submissions" ("student_id" TEXT PRIMARY KEY,
                    "submitted_on" TEXT NOT NULL,
                    "deadline_on" TEXT NOT NULL,
                    "created_at" TEXT DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE "clearance_verifications" (
                    "id" INTEGER PRIMARY KEY AUTOINCREMENT,
                    "clearance_record_id" INTEGER NOT NULL UNIQUE
                        REFERENCES "clearance_records"("id") ON UPDATE CASCADE ON DELETE CASCADE,
                    "verification_token" TEXT NOT NULL,
                    "created_at" TEXT DEFAULT CURRENT_TIMESTAMP,
                    "revoked" INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE "audit_logs" (
                    "id" INTEGER PRIMARY KEY AUTOINCREMENT,
                    "actor" INTEGER NULL REFERENCES "app_users"("id") ON UPDATE CASCADE ON DELETE SET NULL,
                    "action" TEXT NOT NULL,
                    "student_id" TEXT NULL,
                    "office_id" INTEGER NULL REFERENCES "offices"("id") ON UPDATE CASCADE ON DELETE SET NULL,
                    "reason" TEXT,
                    "created_at" TEXT DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE "file_imports" (
                    "id" INTEGER PRIMARY KEY AUTOINCREMENT,
                    "filename" TEXT NOT NULL,
                    "file_type" TEXT NOT NULL,
                    "file_hash" TEXT NOT NULL UNIQUE,
                    "signature_valid" INTEGER NOT NULL,
                    "processed" INTEGER NOT NULL,
                    "imported_at" TEXT DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE "import_rejections" (
                    "id" INTEGER PRIMARY KEY AUTOINCREMENT,
                    "source" TEXT NOT NULL,
                    "row_data" TEXT,
                    "rejection_reason" TEXT NOT NULL,
                    "created_at" TEXT DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE "import_runs" (
                    "id" INTEGER PRIMARY KEY AUTOINCREMENT,
                    "source" TEXT NOT NULL,
                    "filename" TEXT NOT NULL,
                    "accepted" INTEGER NOT NULL DEFAULT 0,
                    "rejected" INTEGER NOT NULL DEFAULT 0,
                    "created_at" TEXT DEFAULT CURRENT_TIMESTAMP
                );

                INSERT INTO "offices" ("id", "office_name")
                SELECT "id", "office_name" FROM "_legacy_offices" ORDER BY "id";

                INSERT INTO "students" ("student_id", "full_name", "program", "year_level", "email", "student_status", "created_at")
                SELECT UPPER(TRIM("student_id")), "full_name",
                       COALESCE(NULLIF(UPPER(TRIM("program")), ''), 'UNSPECIFIED'),
                       "year_level", "email", UPPER(TRIM(COALESCE("student_status", 'ACTIVE'))), "created_at"
                FROM "_legacy_students";

                INSERT INTO "app_users" ("id", "username", "password_hash", "role", "student_id", "office_id", "created_at", "first_name", "last_name")
                SELECT "id", "username", "password_hash", "role",
                       CASE WHEN UPPER(TRIM("student_id")) IN (SELECT "student_id" FROM "students") THEN UPPER(TRIM("student_id")) ELSE NULL END,
                       CASE WHEN "office_id" IN (SELECT "id" FROM "offices") THEN "office_id" ELSE NULL END,
                       "created_at", "first_name", "last_name"
                FROM "_legacy_app_users" ORDER BY "id";

                INSERT INTO "clearance_records" ("id", "student_id", "office_id", "status", "reason", "updated_by", "updated_at")
                SELECT "id", UPPER(TRIM("student_id")), "office_id", UPPER(TRIM("status")), "reason",
                       CASE WHEN "updated_by" IN (SELECT "id" FROM "app_users") THEN "updated_by" ELSE NULL END,
                       "updated_at"
                FROM "_legacy_clearance_records"
                WHERE UPPER(TRIM("student_id")) IN (SELECT "student_id" FROM "students")
                  AND "office_id" IN (SELECT "id" FROM "offices")
                ORDER BY "id";

                INSERT INTO "clearance_submissions" ("student_id", "submitted_on", "deadline_on", "created_at")
                SELECT UPPER(TRIM("student_id")), "submitted_on", "deadline_on", "created_at"
                FROM "_legacy_clearance_submissions"
                WHERE UPPER(TRIM("student_id")) IN (SELECT "student_id" FROM "students");

                INSERT INTO "clearance_verifications" ("id", "clearance_record_id", "verification_token", "created_at", "revoked")
                SELECT "id", "clearance_record_id", "verification_token", "created_at", COALESCE("revoked", 0)
                FROM "_legacy_clearance_verifications"
                WHERE "clearance_record_id" IN (SELECT "id" FROM "clearance_records")
                ORDER BY "id";

                INSERT INTO "audit_logs" ("id", "actor", "action", "student_id", "office_id", "reason", "created_at")
                SELECT "id",
                       CASE WHEN "actor" IN (SELECT "id" FROM "app_users") THEN "actor" ELSE NULL END,
                       "action", "student_id",
                       CASE WHEN "office_id" IN (SELECT "id" FROM "offices") THEN "office_id" ELSE NULL END,
                       "reason", "created_at"
                FROM "_legacy_audit_logs" ORDER BY "id";

                INSERT INTO "file_imports" ("id", "filename", "file_type", "file_hash", "signature_valid", "processed", "imported_at")
                SELECT "id", "filename", "file_type", "file_hash", "signature_valid", "processed", "imported_at"
                FROM "_legacy_file_imports" ORDER BY "id";

                INSERT INTO "import_rejections" ("id", "source", "row_data", "rejection_reason", "created_at")
                SELECT "id", "source", "row_data", "rejection_reason", "created_at"
                FROM "_legacy_import_rejections" ORDER BY "id";

                INSERT INTO "import_runs" ("id", "source", "filename", "accepted", "rejected", "created_at")
                SELECT "id", "source", "filename", "accepted", "rejected", "created_at"
                FROM "_legacy_import_runs" ORDER BY "id";

                CREATE INDEX IF NOT EXISTS "idx_clearance_records_student" ON "clearance_records"("student_id");
                CREATE INDEX IF NOT EXISTS "idx_clearance_records_office_status" ON "clearance_records"("office_id", "status");
                CREATE INDEX IF NOT EXISTS "idx_audit_logs_student" ON "audit_logs"("student_id");
                """
            )
            for tbl in legacy_tables:
                conn.execute(f'DROP TABLE "_legacy_{tbl}";')

        _ensure_student_profile_columns(conn)
        _backfill_normalized_values(conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON;")
        fk_errors = conn.execute("PRAGMA foreign_key_check;").fetchall()
        if fk_errors:
            raise RuntimeError(f"Foreign key violations detected: {fk_errors}")


def get_connection():
    path = _database_path()
    conn = sqlite3.connect(
        path.as_uri() + "?mode=rw",
        uri=True,
        timeout=30,
        factory=SQLiteConnection,
    )
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        if path not in _initialized_paths:
            with _initialization_lock:
                if path not in _initialized_paths:
                    _migrate_schema_integrity(conn)
                    _initialized_paths.add(path)
        return conn
    except Exception:
        conn.close()
        raise


def test_connection():
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT sqlite_version()")
            print("SQLite connected successfully!")
            print(cursor.fetchone()[0])


if __name__ == "__main__":
    test_connection()

