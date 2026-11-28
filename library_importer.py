from normalization import normalize_clearance_status, normalize_program, normalize_student_id
import os
import hashlib
import hmac
import json
import re
import xml.etree.ElementTree as ET

from dotenv import load_dotenv
from datetime import datetime
from decimal import Decimal, InvalidOperation


# ============================================================
# CONFIGURATION
# ============================================================

load_dotenv()

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))

LIBRARY_FILE = os.path.join(
    PROJECT_DIR,
    "drop_folder",
    "library_export_2026-11-20.xml"
)

MANIFEST_FILE = LIBRARY_FILE + ".manifest.json"

STARTER_HMAC_KEY = os.getenv("STARTER_HMAC_KEY", "")

STUDENT_ID_PATTERN = r"^\d{4}-\d{5}$"

EXPECTED_SOURCE = "library"

LIBRARY_OFFICE_ID = 2

ADMIN_USER_ID = 1


# ============================================================
# FILE INTEGRITY VERIFICATION
# ============================================================

def verify_manifest(file_path):
    """
    Verify the manifest signature, SHA-256 hash,
    and source of the manifest.
    """

    manifest_path = file_path + ".manifest.json"

    if not STARTER_HMAC_KEY:
        raise ValueError(
            "STARTER_HMAC_KEY is not configured."
        )

    if not os.path.exists(file_path):
        raise FileNotFoundError(file_path)

    if not os.path.exists(manifest_path):
        raise FileNotFoundError(manifest_path)

    with open(manifest_path, "r", encoding="utf-8") as file:
        manifest = json.load(file)

    signature = manifest.get("signature")

    if not signature:
        raise ValueError(
            "Manifest signature is missing."
        )

    manifest_body = {
        key: value
        for key, value in manifest.items()
        if key != "signature"
    }

    canonical_body = json.dumps(
        manifest_body,
        sort_keys=True,
        separators=(",", ":")
    ).encode()

    expected_signature = hmac.new(
        STARTER_HMAC_KEY.encode(),
        canonical_body,
        hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(
        expected_signature,
        signature
    ):
        raise ValueError(
            "Manifest signature is invalid."
        )

    with open(file_path, "rb") as file:
        file_hash = hashlib.sha256(
            file.read()
        ).hexdigest()

    if file_hash != manifest.get("sha256"):
        raise ValueError(
            "File hash mismatch. File may have been altered."
        )

    if manifest.get("source") != EXPECTED_SOURCE:
        raise ValueError(
            "Manifest source is not Library."
        )

    return manifest


# ============================================================
# VALIDATION HELPERS
# ============================================================

def valid_student_id(student_id):

    return bool(
        re.fullmatch(
            STUDENT_ID_PATTERN,
            student_id or ""
        )
    )


def valid_date(date_string):

    try:

        datetime.strptime(
            date_string,
            "%m/%d/%Y"
        )

        return True

    except (ValueError, TypeError):

        return False


def valid_decimal(value):

    try:

        amount = Decimal(value)

        return (
            amount.is_finite()
            and amount >= 0
        )

    except (InvalidOperation, TypeError):

        return False


def valid_integer(value):

    try:

        number = int(value)

        return (
            str(number) == str(value).strip()
            and number >= 0
        )

    except (ValueError, TypeError):

        return False


# ============================================================
# XML PARSING
# ============================================================

def parse_library_xml(file_path):

    tree = ET.parse(file_path)

    root = tree.getroot()

    borrowers = []

    for borrower in root.findall("borrower"):

        record = {

            "library_card": borrower.get("card"),

            "name": borrower.findtext(
                "name",
                default=""
            ).strip(),

            "student_id": borrower.findtext(
                "studentNo",
                default=""
            ).strip(),

            "program": normalize_program(borrower.findtext(
                "program",
                default=""
            )),

            "year_level": borrower.findtext(
                "yearLevel",
                default=""
            ).strip(),

            "email": borrower.findtext(
                "email",
                default=""
            ).strip(),

            "last_borrowed": borrower.findtext(
                "lastBorrowed",
                default=""
            ).strip(),

            "unreturned_books": borrower.findtext(
                "unreturnedBooks",
                default=""
            ).strip(),

            "unpaid_fines": borrower.findtext(
                "unpaidFines",
                default=""
            ).strip()
        }

        borrowers.append(record)

    return borrowers


# ============================================================
# RECORD VALIDATION
# ============================================================

def validate_borrower(record, known_student_ids):

    errors = []

    VALID_PROGRAMS = {
        "BSA",
        "BSCRIM",
        "BSED-MATH",
        "BSIT",
        "BSIS"
    }

    if not record["library_card"]:

        errors.append(
            "Missing library card number."
        )

    if not record["name"]:

        errors.append(
            "Missing borrower name."
        )

    if not valid_student_id(record["student_id"]):

        errors.append(
            "Invalid student ID format."
        )

    elif record["student_id"] not in known_student_ids:

        errors.append(
            "Student ID not found in Registrar records."
        )

    if not record["program"]:

        errors.append(
            "Missing program."
        )

    elif record["program"] not in VALID_PROGRAMS:

        errors.append(
            "Unknown program code."
        )

    if not valid_integer(record["year_level"]):

        errors.append(
            "Invalid year level."
        )

    elif int(record["year_level"]) not in range(1, 5):

        errors.append(
            "Year level must be between 1 and 4."
        )

    if (
        not record["email"]
        or "@" not in record["email"]
    ):

        errors.append(
            "Invalid email address."
        )

    if not valid_date(record["last_borrowed"]):

        errors.append(
            "Invalid last borrowing date."
        )

    if not valid_integer(record["unreturned_books"]):

        errors.append(
            "Invalid unreturned books count."
        )

    if not valid_decimal(record["unpaid_fines"]):

        errors.append(
            "Invalid unpaid fines amount."
        )

    return errors


# ============================================================
# LOAD REGISTRAR STUDENT IDs
# ============================================================

def load_student_ids():

    from database import get_connection

    with get_connection() as conn:

        with conn.cursor() as cur:

            cur.execute("""
                SELECT student_id
                FROM students
            """)

            known_student_ids = {
                row[0]
                for row in cur.fetchall()
            }

    return known_student_ids


# ============================================================
# VALIDATE ALL RECORDS
# ============================================================

def validate_all_records(
    borrowers,
    known_student_ids
):

    accepted = []

    rejected = []

    seen_student_ids = set()

    seen_library_cards = set()

    for record in borrowers:

        errors = validate_borrower(
            record,
            known_student_ids
        )

        student_id = record["student_id"]

        library_card = record["library_card"]

        if student_id in seen_student_ids:

            errors.append(
                "Duplicate student ID in XML."
            )

        if library_card in seen_library_cards:

            errors.append(
                "Duplicate library card number in XML."
            )

        seen_student_ids.add(student_id)

        seen_library_cards.add(library_card)

        if errors:

            rejected.append({
                "record": record,
                "errors": errors
            })

        else:

            accepted.append(record)

    return accepted, rejected


# ============================================================
# DRY-RUN IMPORT
# ============================================================

def run_dry_run():

    print("=" * 60)

    print("DNSC e-CLEARANCE HUB")

    print("LIBRARY XML IMPORT - DRY RUN")

    print("=" * 60)

    # 1. Verify file integrity

    print("\n[1] Verifying file integrity...")

    manifest = verify_manifest(
        LIBRARY_FILE
    )

    print("Manifest signature: VALID")

    print("File hash: VALID")

    print("Source:", manifest.get("source"))

    print(
        "Expected records:",
        manifest.get("record_count")
    )

    # 2. Parse XML

    print("\n[2] Parsing Library XML...")

    borrowers = parse_library_xml(
        LIBRARY_FILE
    )

    print(
        "Records found:",
        len(borrowers)
    )

    expected_count = manifest.get("record_count")

    if expected_count is not None:

        if len(borrowers) != int(expected_count):

            raise ValueError(
                "Record count mismatch. "
                f"Expected {expected_count}, "
                f"found {len(borrowers)}."
            )

    # 3. Load Registrar IDs

    print("\n[3] Loading Registrar student IDs...")

    known_student_ids = load_student_ids()

    print(
        "Registrar student IDs loaded:",
        len(known_student_ids)
    )

    # 4. Validate records

    print("\n[4] Validating records...")

    accepted, rejected = validate_all_records(
        borrowers,
        known_student_ids
    )

    # 5. Display accepted

    print("\n" + "=" * 60)

    print("ACCEPTED RECORDS")

    print("=" * 60)

    for record in accepted:

        print(
            f"{record['library_card']} | "
            f"{record['student_id']} | "
            f"{record['name']} | "
            f"Books: {record['unreturned_books']} | "
            f"Fines: {record['unpaid_fines']}"
        )

    # 6. Display rejected

    print("\n" + "=" * 60)

    print("REJECTED RECORDS")

    print("=" * 60)

    for item in rejected:

        record = item["record"]

        print(
            f"\n{record['library_card']} | "
            f"{record['student_id']} | "
            f"{record['name']}"
        )

        for error in item["errors"]:

            print("  -", error)

    # 7. Summary

    print("\n" + "=" * 60)

    print("IMPORT SUMMARY")

    print("=" * 60)

    print("Total records:", len(borrowers))

    print("Accepted:", len(accepted))

    print("Rejected:", len(rejected))

    print("\nDRY RUN COMPLETE")

    print("No database records were modified.")


# ============================================================
# ACTUAL LIBRARY IMPORT
# ============================================================

def run_import():

    print("=" * 60)

    print("DNSC e-CLEARANCE HUB")

    print("LIBRARY XML IMPORT - ACTUAL IMPORT")

    print("=" * 60)

    # 1. Verify integrity

    print("\n[1] Verifying file integrity...")

    manifest = verify_manifest(
        LIBRARY_FILE
    )

    print("Manifest signature: VALID")

    print("File hash: VALID")

    # 2. Parse XML

    print("\n[2] Parsing Library XML...")

    borrowers = parse_library_xml(
        LIBRARY_FILE
    )

    print(
        "Records found:",
        len(borrowers)
    )

    expected_count = manifest.get("record_count")

    if expected_count is not None:

        if len(borrowers) != int(expected_count):

            raise ValueError(
                "Record count mismatch. "
                f"Expected {expected_count}, "
                f"found {len(borrowers)}."
            )

    # 3. Load Registrar IDs

    print("\n[3] Loading Registrar records...")

    known_student_ids = load_student_ids()

    print(
        "Registrar records:",
        len(known_student_ids)
    )

    # 4. Validate records

    print("\n[4] Validating records...")

    accepted, rejected = validate_all_records(
        borrowers,
        known_student_ids
    )

    print("Accepted:", len(accepted))

    print("Rejected:", len(rejected))

    # 5. Confirm import

    print("\n" + "=" * 60)

    print("IMPORT CONFIRMATION")

    print("=" * 60)

    print(
        "File:",
        os.path.basename(LIBRARY_FILE)
    )

    print(
        "Accepted records:",
        len(accepted)
    )

    print(
        "Rejected records:",
        len(rejected)
    )

    print("Office: Library (ID 2)")

    confirmation = input(
        "\nType IMPORT to save records to the database: "
    )

    if confirmation != "IMPORT":

        print("\nImport cancelled.")

        print(
            "No database records were modified."
        )

        return

    # 6. Save to database

    print("\n[5] Saving import to database...")

    from database import get_connection

    file_hash = manifest["sha256"]

    filename = os.path.basename(
        LIBRARY_FILE
    )

    # Database transaction
    # Any exception will cause rollback.

    with get_connection() as conn:

        with conn.cursor() as cur:

            # Replay prevention

            cur.execute("""
                SELECT id
                FROM file_imports
                WHERE file_hash = %s
            """, (file_hash,))

            existing_import = cur.fetchone()

            if existing_import:

                raise ValueError(
                    "This file has already been imported. "
                    "Duplicate import rejected."
                )

            # File import history

            cur.execute("""
                INSERT INTO file_imports (
                    filename,
                    file_type,
                    file_hash,
                    signature_valid,
                    processed,
                    imported_at
                )
                VALUES (%s, %s, %s, %s, %s, NOW())
            """, (
                filename,
                "XML",
                file_hash,
                True,
                True
            ))

            # Import run history

            cur.execute("""
                INSERT INTO import_runs (
                    source,
                    filename,
                    accepted,
                    rejected,
                    created_at
                )
                VALUES (%s, %s, %s, %s, NOW())
            """, (
                "library",
                filename,
                len(accepted),
                len(rejected)
            ))

            # Rejection logs

            for item in rejected:

                record = item["record"]

                rejection_reason = "; ".join(
                    item["errors"]
                )

                cur.execute("""
                    INSERT INTO import_rejections (
                        source,
                        row_data,
                        rejection_reason,
                        created_at
                    )
                    VALUES (%s, %s::jsonb, %s, NOW())
                """, (
                    "library",
                    json.dumps(record),
                    rejection_reason
                ))

            # Clearance records

            for record in accepted:

                unreturned_books = int(
                    record["unreturned_books"]
                )

                unpaid_fines = Decimal(
                    record["unpaid_fines"]
                )

                # Determine clearance status

                if (
                    unreturned_books == 0
                    and unpaid_fines == Decimal("0")
                ):

                    status = "CLEARED"

                else:

                    status = "HOLD"

                reason = (
                    f"Unreturned books: {unreturned_books}; "
                    f"Unpaid fines: {unpaid_fines}"
                )

                cur.execute("""
                    INSERT INTO clearance_records (
                        student_id,
                        office_id,
                        status,
                        reason,
                        updated_by,
                        updated_at
                    )
                    VALUES (%s, %s, %s, %s, %s, NOW())

                    ON CONFLICT (student_id, office_id)

                    DO UPDATE SET
                        status = EXCLUDED.status,
                        reason = EXCLUDED.reason,
                        updated_by = EXCLUDED.updated_by,
                        updated_at = NOW()
                """, (
                    normalize_student_id(record["student_id"]),
                    LIBRARY_OFFICE_ID,
                    normalize_clearance_status(status),
                    reason,
                    ADMIN_USER_ID
                ))

    # 7. Success

    print("\n" + "=" * 60)

    print("LIBRARY IMPORT SUCCESSFUL")

    print("=" * 60)

    print("File:", filename)

    print("Accepted:", len(accepted))

    print("Rejected:", len(rejected))

    print(
        "Clearance records processed:",
        len(accepted)
    )

    print("Office: Library")

    print("Database transaction: COMMITTED")

    print("\nImport completed successfully.")


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":

    print("\nSelect import mode:")

    print("1. Dry Run (no database changes)")

    print("2. Actual Import (save to database)")

    choice = input(
        "\nEnter choice (1 or 2): "
    ).strip()

    try:

        if choice == "1":

            run_dry_run()

        elif choice == "2":

            run_import()

        else:

            print("Invalid choice.")

    except Exception as error:

        print("\nIMPORT FAILED")

        print("Reason:", error)
