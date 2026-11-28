from getpass import getpass
from werkzeug.security import generate_password_hash
from database import get_connection


def create_admin():

    username = input("Enter admin username: ").strip()

    password = getpass("Enter admin password: ")
    confirm_password = getpass("Confirm admin password: ")

    if not username or not password:
        print("Username and password cannot be empty.")
        return

    if password != confirm_password:
        print("Passwords do not match.")
        return

    password_hash = generate_password_hash(
        password,
        method="pbkdf2:sha256"
    )

    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:

                cursor.execute(
                    "SELECT id FROM app_users WHERE username = %s",
                    (username,)
                )

                existing_user = cursor.fetchone()

                if existing_user:
                    print("Username already exists.")
                    return

                cursor.execute(
                    """
                    INSERT INTO app_users
                    (username, password_hash, role, student_id, office_id)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (username, password_hash, "admin", None, None)
                )

            conn.commit()

        print("\nAdministrator account created successfully!")

    except Exception as e:
        print("Error creating administrator:", e)


if __name__ == "__main__":
    create_admin()