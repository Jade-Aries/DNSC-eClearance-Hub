import re
from registrar_client import get_all_students


# =========================
# VALIDATION RULES
# =========================

def validate_student(student):
    """
    Validate one Registrar student record.

    Returns:
        list: Validation errors.
               Empty list means the record is valid.
    """

    errors = []

    # Student ID
    student_id = student.get("student_id", "")

    if not student_id:
        errors.append("Missing student ID")

    elif not re.fullmatch(r"\d{4}-\d{5}", student_id):
        errors.append("Invalid student ID format")

    # Names
    if not student.get("first_name"):
        errors.append("Missing first name")

    if not student.get("last_name"):
        errors.append("Missing last name")

    # Program
    if not student.get("program_code"):
        errors.append("Missing program code")

    if not student.get("program_name"):
        errors.append("Missing program name")

    # Year level
    year_level = student.get("year_level")

    if year_level not in [1, 2, 3, 4]:
        errors.append("Invalid year level")

    # Email
    email = student.get("email", "")

    if not email:
        errors.append("Missing email")

    elif not re.fullmatch(
        r"[^@\s]+@[^@\s]+\.[^@\s]+",
        email
    ):
        errors.append("Invalid email format")

    # Enrollment status
    status = student.get("status", "")

    if status not in ["ENROLLED", "LOA", "INACTIVE"]:
        errors.append("Invalid enrollment status")

    return errors


# =========================
# VALIDATE ALL STUDENTS
# =========================

def validate_students(students):
    """
    Validate a list of student records.

    Also checks duplicate student IDs.
    """

    valid_students = []
    rejected_students = []

    seen_ids = set()

    for student in students:

        errors = validate_student(student)

        student_id = student.get("student_id")

        # Duplicate detection
        if student_id in seen_ids:
            errors.append("Duplicate student ID")

        else:
            seen_ids.add(student_id)

        if errors:

            rejected_students.append({
                "student": student,
                "errors": errors
            })

        else:

            valid_students.append(student)

    return valid_students, rejected_students


# =========================
# TESTING
# =========================

if __name__ == "__main__":

    print("Retrieving Registrar students...")

    students = get_all_students()

    print(f"Retrieved {len(students)} students.")
    print("-" * 40)

    valid, rejected = validate_students(students)

    print("VALIDATION RESULTS")
    print("-" * 40)

    print(f"Total records: {len(students)}")
    print(f"Valid records: {len(valid)}")
    print(f"Rejected records: {len(rejected)}")

    if rejected:

        print("\nREJECTED RECORDS")
        print("-" * 40)

        for item in rejected:

            student = item["student"]

            print(
                f"\nStudent ID: "
                f"{student.get('student_id', 'Unknown')}"
            )

            print(
                f"Name: "
                f"{student.get('first_name', '')} "
                f"{student.get('last_name', '')}"
            )

            for error in item["errors"]:
                print(f" - {error}")

    else:

        print("\nAll student records passed validation!")