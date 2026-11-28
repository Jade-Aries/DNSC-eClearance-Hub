import csv
import json
import os
import xml.etree.ElementTree as ET

from datetime import datetime
from pathlib import Path

from registrar_client import get_all_students, RegistrarAPIError


# ============================================================
# CONFIGURATION
# ============================================================

PROJECT_DIR = Path(__file__).resolve().parent
REPORTS_DIR = PROJECT_DIR / "reports"

EXPORT_FIELDS = [
    "student_id",
    "last_name",
    "first_name",
    "middle_initial",
    "program_code",
    "program_name",
    "year_level",
    "email",
    "status"
]


# ============================================================
# EXPORT DIRECTORY
# ============================================================

def ensure_reports_directory():
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)


# ============================================================
# CSV EXPORT
# ============================================================

def export_csv(students, timestamp):
    filename = f"registrar_export_{timestamp}.csv"
    filepath = REPORTS_DIR / filename

    with open(filepath, "w", newline="", encoding="utf-8-sig") as file:

        writer = csv.DictWriter(
            file,
            fieldnames=EXPORT_FIELDS
        )

        writer.writeheader()

        for student in students:
            writer.writerow({
                field: student.get(field, "")
                for field in EXPORT_FIELDS
            })

    return filepath


# ============================================================
# JSON EXPORT
# ============================================================

def export_json(students, timestamp):
    filename = f"registrar_export_{timestamp}.json"
    filepath = REPORTS_DIR / filename

    report = {
        "report_type": "Registrar Student Export",
        "generated_at": datetime.now().isoformat(),
        "total_records": len(students),
        "students": students
    }

    with open(filepath, "w", encoding="utf-8") as file:

        json.dump(
            report,
            file,
            indent=4,
            ensure_ascii=False
        )

    return filepath


# ============================================================
# XML EXPORT
# ============================================================

def export_xml(students, timestamp):
    filename = f"registrar_export_{timestamp}.xml"
    filepath = REPORTS_DIR / filename

    root = ET.Element("registrar_report")

    ET.SubElement(
        root,
        "generated_at"
    ).text = datetime.now().isoformat()

    ET.SubElement(
        root,
        "total_records"
    ).text = str(len(students))

    students_element = ET.SubElement(
        root,
        "students"
    )

    for student in students:

        student_element = ET.SubElement(
            students_element,
            "student"
        )

        for field in EXPORT_FIELDS:

            element = ET.SubElement(
                student_element,
                field
            )

            value = student.get(field, "")

            element.text = (
                str(value)
                if value is not None
                else ""
            )

    tree = ET.ElementTree(root)

    ET.indent(tree, space="    ")

    tree.write(
        filepath,
        encoding="utf-8",
        xml_declaration=True
    )

    return filepath


# ============================================================
# EXPORT ALL FORMATS
# ============================================================

def export_all_students():

    print("=" * 60)
    print("REGISTRAR REPORT EXPORT")
    print("=" * 60)

    ensure_reports_directory()

    print("Connecting to Registrar API...")

    students = get_all_students(size=20)

    if not isinstance(students, list):
        raise ValueError(
            "Registrar API returned invalid student data."
        )

    for student in students:

        if not isinstance(student, dict):
            raise ValueError(
                "Invalid student record received from API."
            )

    timestamp = datetime.now().strftime(
        "%Y%m%d_%H%M%S"
    )

    print(f"Records retrieved: {len(students)}")
    print("Generating CSV, JSON, and XML...")

    csv_file = export_csv(students, timestamp)
    json_file = export_json(students, timestamp)
    xml_file = export_xml(students, timestamp)

    print()
    print("EXPORT COMPLETED SUCCESSFULLY")
    print("-" * 60)

    print(f"CSV:  {csv_file}")
    print(f"JSON: {json_file}")
    print(f"XML:  {xml_file}")

    print()
    print(f"Total records exported: {len(students)}")

    return {
        "csv": csv_file,
        "json": json_file,
        "xml": xml_file,
        "total_records": len(students)
    }


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":

    try:
        export_all_students()

    except RegistrarAPIError as error:

        print("\nREGISTRAR API ERROR")
        print(error)

    except Exception as error:

        print("\nEXPORT FAILED")
        print(error)
