import os
import json
import time
import urllib.request
import urllib.error
import urllib.parse

from dotenv import load_dotenv


# Load environment variables from .env
load_dotenv()


# =========================
# CONFIGURATION
# =========================

BASE_URL = os.getenv(
    "REGISTRAR_API_URL",
    "http://127.0.0.1:8001"
).rstrip("/")

API_KEY = os.getenv("REGISTRAR_API_KEY")

TIMEOUT = 10

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
REGISTRAR_FALLBACK_FILE = os.path.join(PROJECT_DIR, "registrar_students.json")


# =========================
# CUSTOM EXCEPTIONS
# =========================

class RegistrarAPIError(Exception):
    """General Registrar API error."""
    pass


class RegistrarConnectionError(RegistrarAPIError):
    """Connection or timeout error."""
    pass


class RegistrarAuthenticationError(RegistrarAPIError):
    """Invalid Registrar API key."""
    pass


class RegistrarNotFoundError(RegistrarAPIError):
    """Requested student does not exist."""
    pass


# =========================
# LOCAL JSON FALLBACK
# =========================

def _load_fallback_students():
    """Load Registrar student records from registrar_students.json when the API is unreachable."""
    if not os.path.exists(REGISTRAR_FALLBACK_FILE):
        raise RegistrarConnectionError(
            f"Registrar API unreachable and fallback file not found: {REGISTRAR_FALLBACK_FILE}"
        )

    with open(REGISTRAR_FALLBACK_FILE, "r", encoding="utf-8") as f:
        payload = json.load(f)

    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        if isinstance(payload.get("data"), list):
            return payload["data"]
        if isinstance(payload.get("students"), list):
            return payload["students"]

    raise RegistrarAPIError("Invalid format in registrar_students.json fallback file.")


# =========================
# API REQUEST
# =========================

def make_request(endpoint, params=None, authenticated=True):
    """
    Send a GET request to the Registrar API.

    Handles:
    - API authentication
    - Connection errors
    - Timeouts
    - HTTP errors
    - Temporary 503 errors
    """

    if authenticated and not API_KEY:
        raise RegistrarConnectionError(
            "REGISTRAR_API_KEY is missing from environment."
        )

    url = BASE_URL + endpoint

    if params:
        query_string = urllib.parse.urlencode(params)
        url += "?" + query_string

    headers = {
        "Accept": "application/json"
    }

    if authenticated:
        headers["X-API-Key"] = API_KEY

    request = urllib.request.Request(
        url,
        headers=headers,
        method="GET"
    )

    # Retry temporary service errors
    max_attempts = 3

    for attempt in range(max_attempts):

        try:
            with urllib.request.urlopen(
                request,
                timeout=TIMEOUT
            ) as response:

                response_body = response.read().decode("utf-8")

                return json.loads(response_body)

        except urllib.error.HTTPError as error:

            if error.code == 401:
                raise RegistrarAuthenticationError(
                    "Registrar API authentication failed."
                )

            if error.code == 404:
                raise RegistrarNotFoundError(
                    "Registrar endpoint or student not found."
                )

            if error.code == 503 and attempt < max_attempts - 1:

                retry_after = error.headers.get(
                    "Retry-After",
                    "1"
                )

                try:
                    delay = int(retry_after)
                except ValueError:
                    delay = 1

                time.sleep(min(delay, 5))
                continue

            raise RegistrarAPIError(
                f"Registrar API returned HTTP {error.code}: "
                f"{error.reason}"
            )

        except urllib.error.URLError as error:

            raise RegistrarConnectionError(
                f"Cannot connect to Registrar API: {error.reason}"
            )

        except TimeoutError:

            raise RegistrarConnectionError(
                "Registrar API request timed out."
            )

        except json.JSONDecodeError:

            raise RegistrarAPIError(
                "Registrar API returned invalid JSON."
            )

    raise RegistrarAPIError(
        "Registrar API temporarily unavailable after retries."
    )


# =========================
# HEALTH CHECK
# =========================

def check_health():
    """
    Check whether the Registrar API is running.
    """

    return make_request(
        "/api/v1/health",
        authenticated=False
    )


# =========================
# GET ONE STUDENT
# =========================

def get_student(student_id):
    """
    Retrieve one student using their student ID.
    """

    if not student_id:
        raise ValueError("Student ID is required.")

    try:
        return make_request(
            f"/api/v1/students/{student_id}"
        )
    except RegistrarConnectionError:
        for student in _load_fallback_students():
            if str(student.get("student_id", "")).strip().upper() == str(student_id).strip().upper():
                return {"success": True, "data": student}
        raise RegistrarNotFoundError(f"Student {student_id} not found in fallback dataset.")


# =========================
# GET STUDENT PAGE
# =========================

def get_students_page(page=1, size=10):
    """
    Retrieve one page of students.

    Page must be >= 1.
    Size must be between 1 and 20.
    """

    if page < 1:
        raise ValueError("Page must be at least 1.")

    if not 1 <= size <= 20:
        raise ValueError(
            "Page size must be between 1 and 20."
        )

    return make_request(
        "/api/v1/students",
        params={
            "page": page,
            "size": size
        }
    )


# =========================
# GET ALL STUDENTS
# =========================

def get_all_students(size=20):
    """
    Retrieve all students from the Registrar API.

    Automatically handles pagination, and falls back to
    registrar_students.json if the Registrar API is unreachable.
    """

    if not 1 <= size <= 20:
        raise ValueError(
            "Page size must be between 1 and 20."
        )

    all_students = []
    page = 1

    try:
        while True:

            result = get_students_page(
                page=page,
                size=size
            )

            students = result.get("data", [])

            all_students.extend(students)

            if not result.get("has_next", False):
                break

            page += 1

        return all_students

    except RegistrarConnectionError:
        print("Registrar API unavailable; loading records from registrar_students.json fallback...")
        return _load_fallback_students()


# =========================
# TESTING
# =========================

if __name__ == "__main__":

    print("Testing Registrar API client...")
    print("-" * 40)

    try:

        health = check_health()

        print("Health check:", health)

        student = get_student("2026-29417")

        print("\nStudent information:")
        print(json.dumps(student, indent=4))

        students = get_all_students()

        print("\nTotal students retrieved:", len(students))

    except RegistrarAPIError as error:

        print("\nRegistrar API error:")
        print(error)

    except Exception as error:

        print("\nUnexpected error:")
        print(error)