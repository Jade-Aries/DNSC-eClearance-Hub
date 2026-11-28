
import requests


class HubAPIClient:
    """
    Client for communicating with the DNSC e-Clearance Hub REST API.

    This client accesses data exclusively through HTTP endpoints.
    It does not connect directly to the database.
    """

    def __init__(self, base_url="http://127.0.0.1:5000", session_cookie=None):
        self.base_url = base_url.rstrip("/") + "/api/v1"
        self.session = requests.Session()
        self.timeout = 10

        # Reuse the authenticated Flask session when provided.
        if session_cookie:
            self.session.cookies.set(
                "session",
                session_cookie
            )


    def login(self, username, password):
        """
        Authenticate through the existing Flask login page.
        The requests session retains the Flask session cookie.
        """

        login_url = self.base_url.replace(
            "/api/v1", "/login"
        )

        try:
            # First request obtains the login page and session cookie.
            self.session.get(
                login_url,
                timeout=self.timeout
            )

            # Submit credentials through the existing login form.
            response = self.session.post(
                login_url,
                data={
                    "username": username,
                    "password": password
                },
                timeout=self.timeout,
                allow_redirects=True
            )

            response.raise_for_status()

            # Successful login redirects to the dashboard.
            if "/login" in response.url:
                return {
                    "success": False,
                    "error": "Login failed. Check your credentials."
                }

            return {
                "success": True,
                "message": "Login successful."
            }

        except requests.exceptions.RequestException as error:
            return {
                "success": False,
                "error": f"Login request failed: {error}"
            }


    def _request(self, method, endpoint, **kwargs):
        url = f"{self.base_url}/{endpoint.lstrip('/')}"

        try:
            response = self.session.request(
                method=method,
                url=url,
                timeout=self.timeout,
                **kwargs
            )

            response.raise_for_status()

            return response.json()

        except requests.exceptions.Timeout:
            return {
                "success": False,
                "error": "The Hub API request timed out."
            }

        except requests.exceptions.ConnectionError:
            return {
                "success": False,
                "error": "Unable to connect to the Hub API."
            }

        except requests.exceptions.HTTPError as error:
            try:
                return error.response.json()
            except ValueError:
                return {
                    "success": False,
                    "error": f"HTTP error: {error}"
                }

        except ValueError:
            return {
                "success": False,
                "error": "Invalid JSON response from the Hub API."
            }

    def health_check(self):
        return self._request("GET", "/health")

    def get_offices(self):
        return self._request("GET", "/offices")

    def get_students(self, page=1, size=20, search=None):
        params = {
            "page": page,
            "size": size
        }

        if search:
            params["search"] = search

        return self._request(
            "GET",
            "/students",
            params=params
        )

    def get_student(self, student_id):
        return self._request(
            "GET",
            f"/students/{student_id}"
        )

    def get_student_clearance(self, student_id):
        return self._request(
            "GET",
            f"/students/{student_id}/clearance"
        )

    def submit_clearance(self, student_id):
        return self._request(
            "POST",
            f"/students/{student_id}/submit-clearance"
        )

    def get_clearance_records(
        self,
        student_id=None,
        office_id=None,
        status=None
    ):
        params = {}

        if student_id:
            params["student_id"] = student_id

        if office_id:
            params["office_id"] = office_id

        if status:
            params["status"] = status

        return self._request(
            "GET",
            "/clearance",
            params=params
        )

    def update_clearance(self, record_id, status, reason=""):
        payload = {
            "status": status,
            "reason": reason
        }

        return self._request(
            "PUT",
            f"/clearance/{record_id}",
            json=payload
        )

    def create_clearance(
        self,
        student_id,
        status,
        reason="",
        office_id=None
    ):
        payload = {
            "student_id": student_id,
            "status": status,
            "reason": reason
        }

        if office_id is not None:
            payload["office_id"] = office_id

        return self._request(
            "POST",
            "/clearance",
            json=payload
        )


    def get_hold_report(self, office_id=None):
        params = {}

        if office_id:
            params["office_id"] = office_id

        return self._request(
            "GET",
            "/reports/holds",
            params=params
        )
