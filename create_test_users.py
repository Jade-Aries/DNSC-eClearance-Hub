from getpass import getpass

from database import get_connection
from werkzeug.security import generate_password_hash


def create_user(username, password, role, student_id=None, office_id=None):
    password_hash = generate_password_hash(
        password,
        method="pbkdf2:sha256"
    )

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO app_users
                    (username, password_hash, role, student_id, office_id)
                VALUES (%s, %s, %s, %s, %s)
            """, (username, password_hash, role, student_id, office_id))

        conn.commit()

    print(f"{role.capitalize()} account created: {username}")


if __name__ == "__main__":
    student_password = getpass("Set test student password: ")
    staff_password = getpass("Set test staff password: ")

    create_user(
        username="student_test",
        password=student_password,
        role="student",
        student_id="2026-00001"
    )

    create_user(
        username="staff_test",
        password=staff_password,
        role="staff",
        office_id=1
    )