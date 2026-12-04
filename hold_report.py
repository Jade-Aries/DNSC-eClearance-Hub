import os
import csv

from datetime import datetime
from automation import write_log
from database import get_connection


# ============================================================
# DNSC E-CLEARANCE HUB - DAILY HOLD REPORT
# ============================================================

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))

REPORT_FOLDER = os.path.join(
    PROJECT_DIR,
    "reports"
)

os.makedirs(REPORT_FOLDER, exist_ok=True)


# ============================================================
# MASK STUDENT ID
# ============================================================

def mask_student_id(student_id):

    if not student_id:
        return ""

    student_id = str(student_id)

    if "-" in student_id:

        year, number = student_id.split("-", 1)

        if len(number) > 3:
            return year + "-" + ("*" * (len(number) - 3)) + number[-3:]

    if len(student_id) > 3:
        return ("*" * (len(student_id) - 3)) + student_id[-3:]

    return student_id


def _format_timestamp(value):
    if not value:
        return ""
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value).strip()


# ============================================================
# GENERATE DAILY HOLD REPORT
# ============================================================

def generate_report():

    generated_at = datetime.now()

    report_date = generated_at.strftime("%Y-%m-%d")

    timestamp = generated_at.strftime("%Y%m%d_%H%M%S")

    report_file = os.path.join(
        REPORT_FOLDER,
        f"hold_report_{timestamp}.csv"
    )

    print("=" * 60)
    print("DNSC E-CLEARANCE HUB")
    print("DAILY STUDENT HOLD REPORT")
    print("=" * 60)

    print(f"Report date: {report_date}")
    print(f"Generated: {generated_at.strftime('%Y-%m-%d %H:%M:%S')}")

    # Retrieve HOLD clearance records grouped by office.
    with get_connection() as conn:

        with conn.cursor() as cursor:

            cursor.execute("""
                SELECT
                    o.office_name,
                    COUNT(cr.id) OVER (
                        PARTITION BY o.id
                    ) AS hold_count,
                    s.student_id,
                    s.full_name,
                    cr.updated_at

                FROM offices o

                LEFT JOIN clearance_records cr
                    ON cr.office_id = o.id
                    AND cr.status = 'HOLD'

                LEFT JOIN students s
                    ON s.student_id = cr.student_id

                ORDER BY
                    o.office_name,
                    s.full_name
            """)

            records = cursor.fetchall()

    office_counts = {}

    # Generate the CSV report.
    with open(
        report_file,
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as file:

        writer = csv.writer(file)

        writer.writerow([
            "Report Date",
            "Office",
            "Total Students on HOLD",
            "Student ID (Masked)",
            "Student Name",
            "Last Updated"
        ])

        for row in records:

            office_name = row[0]
            hold_count = row[1]
            student_id = row[2]
            full_name = row[3]
            updated_at = row[4]

            office_counts[office_name] = hold_count

            writer.writerow([
                report_date,
                office_name,
                hold_count,
                mask_student_id(student_id),
                full_name or "",
                _format_timestamp(updated_at)
            ])

    # Display report summary.
    print("\nHOLD SUMMARY BY OFFICE")
    print("-" * 40)

    total_holds = 0

    for office_name, count in office_counts.items():

        print(f"{office_name}: {count} student(s) on HOLD")

        total_holds += count

    print("-" * 40)
    print(f"TOTAL HOLD RECORDS: {total_holds}")

    print(f"\nReport saved to: {report_file}")

    print("HOLD REPORT GENERATED")

    return report_file


# ============================================================
# MAIN
# ============================================================


if __name__ == "__main__":

    generate_report()