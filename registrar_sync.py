from normalization import normalize_program, normalize_student_id, normalize_student_status
from registrar_client import get_all_students
from registrar_validation import validate_students
from database import get_connection


# =========================
# STATUS MAPPING
# =========================

def map_student_status(registrar_status):
    """
    Convert Registrar enrollment status
    into the status used by our database.
    """

    status_mapping = {
        "ENROLLED": "ACTIVE",
        "LOA": "LOA",
        "INACTIVE": "INACTIVE",
        "GRADUATED": "GRADUATED",
        "DROPPED": "DROPPED",
    }
    mapped = status_mapping.get((registrar_status or "").strip().upper(), registrar_status or "INACTIVE")
    return normalize_student_status(mapped)


# =========================
# NAME FORMATTING
# =========================

def format_full_name(student):
    """
    Construct the student's full name.
    """

    first_name = student.get("first_name", "")
    middle_initial = student.get("middle_initial", "")
    last_name = student.get("last_name", "")

    if middle_initial:
        return (
            f"{first_name} "
            f"{middle_initial}. "
            f"{last_name}"
        )

    return f"{first_name} {last_name}"


# =========================
# PREVIEW
# =========================

def preview_sync(valid_students):
    """
    Show which students are new
    and which already exist.
    """

    with get_connection() as conn:

        with conn.cursor() as cur:

            cur.execute("""
                SELECT student_id
                FROM students
            """)

            existing_ids = {
                row[0]
                for row in cur.fetchall()
            }

    new_students = []
    existing_students = []

    for student in valid_students:

        student_id = student["student_id"]

        if student_id in existing_ids:
            existing_students.append(student)

        else:
            new_students.append(student)

    print("\n" + "=" * 50)
    print("SYNCHRONIZATION PREVIEW")
    print("=" * 50)

    print(f"Valid Registrar records: {len(valid_students)}")
    print(f"Existing students: {len(existing_students)}")
    print(f"New students: {len(new_students)}")

    print("\nSTUDENTS TO BE IMPORTED")

    for student in new_students:

        print(
            f"{student['student_id']} - "
            f"{format_full_name(student)}"
        )

    print("\nSTUDENTS THAT WILL BE SKIPPED")

    for student in existing_students:

        print(
            f"{student['student_id']} - "
            f"{format_full_name(student)}"
        )

    return new_students, existing_students


# =========================
# ACTUAL IMPORT
# =========================

def import_students(students):
    """
    Insert new Registrar students.

    Existing student records will not be overwritten.
    All inserts are handled in one transaction.
    """

    imported_count = 0
    skipped_count = 0

    conn = get_connection()

    try:

        with conn.cursor() as cur:

            for student in students:

                full_name = format_full_name(student)

                program = normalize_program(student.get("program_code") or student.get("program_name"))

                year_level = student["year_level"]

                email = student["email"]

                student_status = map_student_status(
                    student["status"]
                )

                cur.execute("""
                    INSERT INTO students (
                        student_id,
                        full_name,
                        program,
                        year_level,
                        email,
                        student_status
                    )
                    VALUES (
                        %s, %s, %s, %s, %s, %s
                    )
                    ON CONFLICT (student_id)
                    DO NOTHING
                """, (
                    normalize_student_id(student["student_id"]),
                    full_name,
                    program,
                    year_level,
                    email,
                    student_status
                ))

                if cur.rowcount == 1:
                    imported_count += 1

                else:
                    skipped_count += 1

        # Commit only after all records succeed
        conn.commit()

        return imported_count, skipped_count

    except Exception:

        conn.rollback()

        raise

    finally:

        conn.close()


# =========================
# MAIN
# =========================

def main():

    print("=" * 50)
    print("REGISTRAR STUDENT SYNCHRONIZATION")
    print("=" * 50)

    # Retrieve students
    print("\nFetching Registrar records...")

    students = get_all_students()

    print(f"Retrieved: {len(students)} students")

    # Validate
    print("\nValidating records...")

    valid_students, rejected_students = validate_students(
        students
    )

    print(f"Valid: {len(valid_students)}")
    print(f"Rejected: {len(rejected_students)}")

    # Stop if validation fails
    if rejected_students:

        print("\nImport cancelled.")
        print("Please review rejected records first.")

        return

    # Preview
    new_students, existing_students = preview_sync(
        valid_students
    )

    if not new_students:

        print("\nNo new students to import.")

        return

    # Confirmation
    print("\nWARNING: This will insert new records")
    print("into the local SQLite students table.")
    print("Existing records will NOT be overwritten.")
    print("No records will be deleted.")

    confirmation = input(
        "\nType IMPORT to proceed: "
    )

    if confirmation != "IMPORT":

        print("\nImport cancelled.")
        print("No database changes were made.")

        return

    # Import
    print("\nImporting students...")

    try:

        imported, skipped = import_students(
            new_students
        )

        print("\n" + "=" * 50)
        print("IMPORT COMPLETED")
        print("=" * 50)

        print(f"Successfully imported: {imported}")
        print(f"Skipped: {skipped}")

        print("\nDatabase transaction committed.")

    except Exception as error:

        print("\nIMPORT FAILED")

        print(f"Error: {error}")

        print("\nAll changes were rolled back.")
        print("No partial import was committed.")


if __name__ == "__main__":

    main()