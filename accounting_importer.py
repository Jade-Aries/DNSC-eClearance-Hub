from normalization import normalize_clearance_status, normalize_student_id
import os
import csv
import hashlib
import hmac
import json
import re

from datetime import datetime
from decimal import Decimal, InvalidOperation
from dotenv import load_dotenv


# ============================================================
# CONFIGURATION
# ============================================================

load_dotenv()

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))

ACCOUNTING_FILE = os.path.join(
    PROJECT_DIR,
    "drop_folder",
    "accounting_balances_2026-11-20.csv"
)

MANIFEST_FILE = ACCOUNTING_FILE + ".manifest.json"

STARTER_HMAC_KEY = os.getenv("STARTER_HMAC_KEY", "")

EXPECTED_SOURCE = "accounting"

STUDENT_ID_PATTERN = r"^\d{4}-\d{5}$"

ACCOUNTING_OFFICE_ID = 3

ADMIN_USER_ID = 1


# ============================================================
# FILE INTEGRITY VERIFICATION
# ============================================================

def verify_manifest(file_path):

    manifest_path = file_path + ".manifest.json"

    if not STARTER_HMAC_KEY:
        raise ValueError(
            "STARTER_HMAC_KEY is not configured."
        )

    if not os.path.exists(file_path):
        raise FileNotFoundError(file_path)

    if not os.path.exists(manifest_path):
        raise FileNotFoundError(manifest_path)

    with open(
        manifest_path,
        "r",
        encoding="utf-8"
    ) as file:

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
            "File hash mismatch. "
            "File may have been altered."
        )

    if manifest.get("source") != EXPECTED_SOURCE:

        raise ValueError(
            "Manifest source is not Accounting."
        )

    if manifest.get("file") != os.path.basename(file_path):

        raise ValueError(
            "Manifest filename mismatch."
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


def parse_amount(value):

    try:

        cleaned = str(value).strip().replace(",", "")

        amount = Decimal(cleaned)

        if not amount.is_finite():

            return None

        if amount < 0:

            return None

        return amount

    except (InvalidOperation, ValueError, TypeError):

        return None


def valid_date(date_string):

    if not date_string:

        return True

    try:

        datetime.strptime(
            date_string,
            "%Y-%m-%d"
        )

        return True

    except ValueError:

        return False


# ============================================================
# CSV PARSING
# ============================================================

def parse_accounting_csv(file_path):

    records = []

    required_columns = {
        "StudentNo",
        "Name",
        "Term",
        "Assessed",
        "Paid",
        "Balance",
        "LastPaymentDate"
    }

    with open(
        file_path,
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.DictReader(file)

        if reader.fieldnames is None:

            raise ValueError(
                "CSV file has no header."
            )

        actual_columns = set(
            reader.fieldnames
        )

        missing_columns = (
            required_columns - actual_columns
        )

        if missing_columns:

            raise ValueError(
                "Missing CSV columns: "
                + ", ".join(sorted(missing_columns))
            )

        for row in reader:

            record = {

                "student_id": (
                    row.get("StudentNo") or ""
                ).strip(),

                "name": (
                    row.get("Name") or ""
                ).strip(),

                "term": (
                    row.get("Term") or ""
                ).strip(),

                "assessed": (
                    row.get("Assessed") or ""
                ).strip(),

                "paid": (
                    row.get("Paid") or ""
                ).strip(),

                "balance": (
                    row.get("Balance") or ""
                ).strip(),

                "last_payment_date": (
                    row.get("LastPaymentDate") or ""
                ).strip()
            }

            records.append(record)

    return records


# ============================================================
# LOAD REGISTRAR STUDENT IDS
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
# RECORD VALIDATION
# ============================================================

def validate_accounting_record(
    record,
    known_student_ids
):

    errors = []

    student_id = record["student_id"]

    if not student_id:

        errors.append(
            "Missing student ID."
        )

    elif not valid_student_id(student_id):

        errors.append(
            "Invalid student ID format."
        )

    elif student_id not in known_student_ids:

        errors.append(
            "Student ID not found in Registrar records."
        )

    if not record["name"]:

        errors.append(
            "Missing student name."
        )

    if not record["term"]:

        errors.append(
            "Missing academic term."
        )

    assessed = parse_amount(
        record["assessed"]
    )

    paid = parse_amount(
        record["paid"]
    )

    balance = parse_amount(
        record["balance"]
    )

    if assessed is None:

        errors.append(
            "Invalid assessed amount."
        )

    if paid is None:

        errors.append(
            "Invalid paid amount."
        )

    if balance is None:

        errors.append(
            "Invalid balance amount."
        )

    # Financial consistency checks

    if (
        assessed is not None
        and paid is not None
        and paid > assessed
    ):

        errors.append(
            "Paid amount exceeds assessed amount."
        )

    if (
        assessed is not None
        and paid is not None
        and balance is not None
    ):

        expected_balance = assessed - paid

        if expected_balance != balance:

            errors.append(
                "Balance does not match "
                "Assessed minus Paid."
            )

    payment_date = record[
        "last_payment_date"
    ]

    if not valid_date(payment_date):

        errors.append(
            "Invalid last payment date."
        )

    if (
        paid is not None
        and paid > Decimal("0.00")
        and not payment_date
    ):

        errors.append(
            "Payment date is missing "
            "despite recorded payment."
        )

    return errors


# ============================================================
# VALIDATE ALL RECORDS
# ============================================================

def validate_all_records(
    records,
    known_student_ids
):

    accepted = []

    rejected = []

    seen_student_ids = set()

    for record in records:

        errors = validate_accounting_record(
            record,
            known_student_ids
        )

        student_id = record["student_id"]

        if student_id in seen_student_ids:

            errors.append(
                "Duplicate student ID in CSV."
            )

        seen_student_ids.add(student_id)

        if errors:

            rejected.append({
                "record": record,
                "errors": errors
            })

        else:

            accepted.append(record)

    return accepted, rejected


# ============================================================
# DISPLAY RESULTS
# ============================================================

def display_results(
    records,
    accepted,
    rejected
):

    print("\n" + "=" * 60)

    print("ACCEPTED RECORDS")

    print("=" * 60)

    for record in accepted:

        print(
            f"{record['student_id']} | "
            f"{record['name']} | "
            f"Balance: {record['balance']}"
        )

    print("\n" + "=" * 60)

    print("REJECTED RECORDS")

    print("=" * 60)

    for item in rejected:

        record = item["record"]

        print(
            f"\n{record['student_id']} | "
            f"{record['name']}"
        )

        for error in item["errors"]:

            print("  -", error)

    print("\n" + "=" * 60)

    print("IMPORT SUMMARY")

    print("=" * 60)

    print("Total records:", len(records))

    print("Accepted:", len(accepted))

    print("Rejected:", len(rejected))


# ============================================================
# PREPARE IMPORT
# ============================================================

def prepare_import():

    print("\n[1] Verifying file integrity...")

    manifest = verify_manifest(
        ACCOUNTING_FILE
    )

    print("Manifest signature: VALID")

    print("File hash: VALID")

    print("Source:", manifest["source"])

    print(
        "Expected records:",
        manifest["record_count"]
    )

    print("\n[2] Parsing Accounting CSV...")

    records = parse_accounting_csv(
        ACCOUNTING_FILE
    )

    print("Records found:", len(records))

    if len(records) != int(
        manifest["record_count"]
    ):

        raise ValueError(
            "Record count mismatch. "
            f"Expected {manifest['record_count']}, "
            f"found {len(records)}."
        )

    print("\n[3] Loading Registrar records...")

    known_student_ids = load_student_ids()

    print(
        "Registrar records:",
        len(known_student_ids)
    )

    print("\n[4] Validating records...")

    accepted, rejected = validate_all_records(
        records,
        known_student_ids
    )

    print("Accepted:", len(accepted))

    print("Rejected:", len(rejected))

    return (
        manifest,
        records,
        accepted,
        rejected
    )


# ============================================================
# DRY RUN
# ============================================================

def run_dry_run():

    print("=" * 60)

    print("DNSC e-CLEARANCE HUB")

    print("ACCOUNTING CSV IMPORT - DRY RUN")

    print("=" * 60)

    (
        manifest,
        records,
        accepted,
        rejected
    ) = prepare_import()

    display_results(
        records,
        accepted,
        rejected
    )

    print("\nDRY RUN COMPLETE")

    print("No database records were modified.")


# ============================================================
# ACTUAL ACCOUNTING IMPORT
# ============================================================

def run_import():

    print("=" * 60)

    print("DNSC e-CLEARANCE HUB")

    print("ACCOUNTING CSV IMPORT - ACTUAL IMPORT")

    print("=" * 60)

    (
        manifest,
        records,
        accepted,
        rejected
    ) = prepare_import()

    print("\n" + "=" * 60)

    print("IMPORT CONFIRMATION")

    print("=" * 60)

    filename = os.path.basename(
        ACCOUNTING_FILE
    )

    print("File:", filename)

    print("Accepted records:", len(accepted))

    print("Rejected records:", len(rejected))

    print("Office: Accounting (ID 3)")

    confirmation = input(
        "\nType IMPORT to save records to the database: "
    )

    if confirmation != "IMPORT":

        print("\nImport cancelled.")

        print("No database records were modified.")

        return

    print("\n[5] Saving import to database...")

    from database import get_connection

    file_hash = manifest["sha256"]

    with get_connection() as conn:

        with conn.cursor() as cur:

            # Replay prevention

            cur.execute("""
                SELECT id
                FROM file_imports
                WHERE file_hash = %s
            """, (file_hash,))

            if cur.fetchone():

                raise ValueError(
                    "This file has already been imported. "
                    "Duplicate import rejected."
                )

            # Import history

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
                "CSV",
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
                "accounting",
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
                    "accounting",
                    json.dumps(record),
                    rejection_reason
                ))

            # Clearance records

            for record in accepted:

                balance = parse_amount(
                    record["balance"]
                )

                if balance == Decimal("0.00"):

                    status = "CLEARED"

                else:

                    status = "HOLD"

                reason = (
                    f"Term: {record['term']}; "
                    f"Assessed: {record['assessed']}; "
                    f"Paid: {record['paid']}; "
                    f"Balance: {record['balance']}"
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
                    ACCOUNTING_OFFICE_ID,
                    normalize_clearance_status(status),
                    reason,
                    ADMIN_USER_ID
                ))

    print("\n" + "=" * 60)

    print("ACCOUNTING IMPORT SUCCESSFUL")

    print("=" * 60)

    print("File:", filename)

    print("Accepted:", len(accepted))

    print("Rejected:", len(rejected))

    print(
        "Clearance records processed:",
        len(accepted)
    )

    print("Office: Accounting")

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