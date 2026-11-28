from database import get_connection


REQUIRED_OFFICES = ["Library", "Accounting", "Student Affairs"]


def evaluate_student_clearance(student_id):

    with get_connection() as conn:
        with conn.cursor() as cur:

            # Verify student exists
            cur.execute("""
                SELECT student_id, full_name, student_status
                FROM students
                WHERE student_id = %s
            """, (student_id,))

            student = cur.fetchone()

            if not student:
                return {
                    "success": False,
                    "message": "Student not found."
                }

            # Retrieve office clearance records
            cur.execute("""
                SELECT
                    o.office_name,
                    cr.status,
                    cr.reason,
                    cr.updated_at
                FROM clearance_records cr
                JOIN offices o
                    ON cr.office_id = o.id
                WHERE cr.student_id = %s
            """, (student_id,))

            records = cur.fetchall()

    office_records = []

    for record in records:
        office_records.append({
            "office_name": record[0],
            "status": record[1],
            "reason": record[2],
            "updated_at": record[3]
        })

    # Identify missing required offices
    recorded_offices = [
        record["office_name"]
        for record in office_records
    ]

    missing_offices = [
        office
        for office in REQUIRED_OFFICES
        if office not in recorded_offices
    ]

    # Determine overall clearance
    statuses = [
        record["status"]
        for record in office_records
        if record["office_name"] in REQUIRED_OFFICES
    ]

    if "HOLD" in statuses:
        overall_status = "HOLD"

    elif missing_offices:
        overall_status = "PENDING"

    elif all(status == "CLEARED" for status in statuses):
        overall_status = "CLEARED"

    else:
        overall_status = "PENDING"

    return {
        "success": True,
        "student": {
            "student_id": student[0],
            "full_name": student[1],
            "student_status": student[2]
        },
        "overall_status": overall_status,
        "office_records": office_records,
        "missing_offices": missing_offices
    }