# DNSC e-Clearance Hub REST API Documentation



## 1. Overview



The DNSC e-Clearance Hub provides a REST API for student information, clearance records, office information, clearance submissions and deadlines, HOLD reports, and Registrar clearance exports.



**Base URL:** `/api/v1`



**Technology:**

\- Python Flask

\- SQLite

\- REST API

\- JSON



## 2. Authentication and Authorization



Protected endpoints require an authenticated user session.



Roles:

\- Student: Can view their own student information and clearance.

\- Staff: Can access student records and clearance information according to office permissions.

\- Admin: Has administrative access.



HTTP Status Codes:

\- 200: Successful request

\- 400: Invalid request

\- 401: Authentication required

\- 403: Access denied

\- 404: Resource not found

\- 500: Internal server error

Query parameters must be documented for their endpoint. Unknown or repeated
query parameters are rejected with HTTP 400.



## 3. API Endpoints



### Endpoint 1: Health Check



**Method:** GET  

**URL:** `/api/v1/health`  

**Description:** Checks API availability and database connectivity.  

**Authentication:** Not required.  

**Response:** 200 OK



### Endpoint 2: List Offices



**Method:** GET  

**URL:** `/api/v1/offices`  

**Description:** Returns available clearance offices.  

**Authentication:** Not required.  

**Response:** 200 OK



### Endpoint 3: List Students


**Method:** GET  

**URL:** `/api/v1/students`  

**Description:** Returns a paginated list of students.  

**Authentication:** Staff or Admin.


Query Parameters:

\- page: Page number

\- size: Number of records per page

\- search: Search keyword


Responses:

\- 200: Successful

\- 401: Authentication required

\- 403: Access denied



### Endpoint 4: Get Student Information



**Method:** GET  

**URL:** `/api/v1/students/<student\_id>`  

**Description:** Retrieves a specific student's information.  

**Authentication:** Student (own record), Staff, or Admin.



Responses:

\- 200: Student found

\- 401: Authentication required

\- 403: Access denied

\- 404: Student not found



### Endpoint 5: Get Student Clearance



**Method:** GET  

**URL:** `/api/v1/students/<student\_id>/clearance`  

**Description:** Retrieves clearance information for a specific student.  

**Authentication:** Student (own record), Staff, or Admin.



Responses:

\- 200: Clearance information returned

\- 401: Authentication required

\- 403: Access denied

\- 404: Student not found



The `GET /api/v1/students/<student_id>/clearance` success response also includes
`submission`: `null` before submission, or the student's `submitted_on`,
`deadline_on`, and `working_days` after submitting.

### Endpoint 6: List Clearance Records



**Method:** GET  

**URL:** `/api/v1/clearance`  

**Description:** Returns clearance records with optional filters.  

**Authentication:** Staff or Admin.



Query Parameters:

\- student\_id: Filter by student ID

\- office\_id: Filter by office

\- status: Filter by clearance status (HOLD or CLEARED)



Responses:

\- 200: Successful

\- 400: Invalid filter

\- 401: Authentication required

\- 403: Access denied



### Endpoint 7: Update Clearance Record



**Method:** PUT  

**URL:** `/api/v1/clearance/<record\_id>`  

**Description:** Updates a student's clearance status and reason.  

**Authentication:** Staff or Admin.



Request Body (JSON):



```json

{

&#x20;   "status": "HOLD",

&#x20;   "reason": "Unreturned library books"

}

```



Allowed Status Values:

\- HOLD

\- CLEARED



Validation Rules:

\- Status must be HOLD or CLEARED.

\- HOLD requires a reason.

\- Unexpected fields are rejected.

\- Staff can only update records belonging to their authorized office.



Responses:

\- 200: Successfully updated

\- 400: Invalid request

\- 401: Authentication required

\- 403: Access denied

\- 404: Record not found

\- 500: Server error



### Endpoint 8: HOLD Report



**Method:** GET  

**URL:** `/api/v1/reports/holds`  

**Description:** Returns the number of students on HOLD per office.  

**Authentication:** Staff or Admin.



Query Parameters:

\- office\_id: Optional office filter



Responses:

\- 200: Report generated

\- 400: Invalid office ID

\- 401: Authentication required

\- 403: Access denied

### Endpoint 9: Create Clearance Record

**Method:** POST

**URL:** `/api/v1/clearance`

**Description:** Creates a new clearance record for a student under an authorized clearance office.

**Authentication:** Staff or Admin.

**Request Body (JSON):**

```json
{
    "student_id": "2023-00999999",
    "status": "HOLD",
    "reason": "Organization Membership: Outstanding membership requirement"
}
```

Admin requests may additionally include:
- `office_id`: The clearance office ID.

**Validation Rules:**
- Student ID is required.
- Status must be HOLD or CLEARED.
- HOLD requires a reason.
- Unexpected fields are rejected.
- Staff can only create records for their assigned office.
- Student and office must exist.
- Duplicate student-office clearance records are rejected.

**Responses:**
- 201: Clearance record created successfully.
- 400: Invalid request.
- 401: Authentication required.
- 403: Access denied.
- 404: Student or office not found.
- 409: Clearance record already exists.
- 500: Server error.

**Audit Logging:**
- Records the staff/admin actor.
- Records the action `CLEARANCE_RECORD_CREATED`.
- Records the student ID and office ID.
- Records the clearance status and reason.



## 4. Security Features



\- Authentication through user sessions.

\- Role-Based Access Control (RBAC).

\- Student record privacy restrictions.

\- Office-level staff authorization.

\- Parameterized database queries.

\- JSON request validation.

\- Status allow-list validation.

\- Audit logging of clearance updates.

\- Audit logging of clearance record creation.

\- Audit logs record the actor, action, student ID, office ID, and reason.


### Endpoint 10: Verify Clearance QR Token

**Method:** GET  
**URL:** `/api/v1/verify/<token>`  
**Description:** Publicly verifies a clearance token generated for a clearance slip.  
**Authentication:** Not required.

**Responses:**

- 200: Token is valid and not revoked.
- 400: Verification token is invalid or exceeds 128 characters.
- 403: Token has been revoked or is invalid or expired.
- 404: Token not found.
- 500: Verification service error.

### Endpoint 11: Philippine Holidays

**Method:** GET  
**URL:** `/api/v1/holidays/<year>`  
**Description:** Returns Philippine public holidays for a year.  
**Authentication:** Authenticated user.

Responses:

- 200: Holidays returned.
- 400: Year outside 1900–2100.
- 401: Authentication required.
- 503: Holiday service unavailable.

### Endpoint 12: Calculate Clearance Deadline

**Method:** POST  
**URL:** `/api/v1/deadline`  
**Description:** Calculates a deadline excluding Philippine public holidays and weekends.  
**Authentication:** Staff or Admin.

**Request Body (JSON):**

```json
{
    "start_date": "2026-11-24",
    "working_days": 5
}
```

**Validation Rules:**
- Only `start_date` and `working_days` are accepted.
- `start_date` must use the `YYYY-MM-DD` format and represent a valid date.
- `working_days` must be an integer from 0 to 3650.
- Boolean values are not accepted as integers.
- Missing or unexpected JSON fields are rejected.

**Example Successful Response (200):**

```json
{
    "success": true,
    "start_date": "2026-11-24",
    "working_days": 5,
    "deadline": "2026-12-02",
    "country": "PH",
    "calendar": "Philippine public holidays and weekends excluded"
}
```

**Responses:**
- 200: Deadline calculated successfully.
- 400: Invalid JSON, fields, date, or working-days value.
- 401: Authentication required.
- 403: Access denied.
- 503: Philippine holiday service unavailable.


### Endpoint 13: Submit Clearance

**Method:** POST  
**URL:** `/api/v1/students/<student_id>/submit-clearance`  
**Authentication:** The student whose ID is in the path.  
**Request:** Empty body. The API records the submission date in Philippine time
and calculates a deadline five working days later. The submission date is Day 0.

Example response:

```json
{
    "success": true,
    "submitted_on": "2026-11-25",
    "deadline": "2026-12-02",
    "working_days": 5,
    "already_submitted": false
}
```

Responses: 201 for a new submission, 200 for an existing submission, 400 for
unexpected request fields, 401 for unauthenticated requests, 403 for another
student's record, 404 if the student does not exist, and 503 if the holiday
service is unavailable.

### Endpoint 14: Registrar Clearance Report Export

**Method:** GET  
**URL:** `/api/v1/reports/registrar?format=csv|json|xml`  
**Authentication:** Registrar office staff or Admin.  
**Request:** Optional `format` query parameter; defaults to `csv`. Only `csv`,
`json`, and `xml` are accepted. Unknown query parameters are rejected.

The downloadable report contains each student's Registrar master-record fields,
Library, Accounting, and Student Affairs statuses and reasons, plus an overall
status. Missing office records are reported as `PENDING`.

Responses: 200 returns an attachment; 400 indicates an unsupported format or
unexpected query parameter; 401 indicates authentication is required; 403
indicates that the user is not an Admin or Registrar-office staff member; 500
indicates report generation failed.

## 5. API Summary

| Method | Endpoint | Access |
|--------|----------|--------|
| GET | /health | Public |
| GET | /offices | Public |
| GET | /students | Staff/Admin |
| GET | /students/<student_id> | Student/Staff/Admin |
| GET | /students/<student_id>/clearance | Student/Staff/Admin |
| GET | /clearance | Staff/Admin |
| POST | /clearance | Staff/Admin |
| PUT | /clearance/<record_id> | Staff/Admin |
| GET | /reports/holds | Staff/Admin |
| GET | /reports/registrar?format=csv\|json\|xml | Registrar Staff/Admin |
| GET | /verify/<token> | Public |
| GET | /holidays/<year> | Authenticated |
| POST | /deadline | Staff/Admin |
| POST | /students/<student_id>/submit-clearance | Student (own record) |

All endpoints are prefixed with `/api/v1`.

## 6. API Contract Matrix

| Method and path | Request fields | Success response shape | Status codes |
|---|---|---|---|
| `GET /health` | None | `success`, `status`, `database` | 200, 500 |
| `GET /offices` | None | `success`, `count`, `data[{id, office_name}]` | 200, 500 |
| `GET /students` | Query: `page`, `size`, optional `search` | `success`, pagination fields, `data` student records | 200, 400, 401, 403, 500 |
| `GET /students/<student_id>` | Path: `student_id` | `success`, `data` student record | 200, 401, 403, 404, 500 |
| `GET /students/<student_id>/clearance` | Path: `student_id` | `success`, `student_id`, `count`, `data`, `submission` | 200, 401, 403, 404, 500 |
| `POST /students/<student_id>/submit-clearance` | Path: `student_id`; empty body | `success`, `submitted_on`, `deadline`, `working_days`, `already_submitted` | 201, 200, 400, 401, 403, 404, 503 |
| `GET /clearance` | Optional query: `student_id`, `office_id`, `status` | `success`, `count`, `data` clearance records | 200, 400, 401, 403, 500 |
| `POST /clearance` | JSON: `student_id`, `status`, `reason`; Admin also supplies `office_id` | `success`, `message`, `data` new record | 201, 400, 401, 403, 404, 409, 500 |
| `PUT /clearance/<record_id>` | JSON: `status`, `reason` | `success`, `message`, `data` updated record | 200, 400, 401, 403, 404, 500 |
| `GET /reports/holds` | Optional query: `office_id` | `success`, `total_holds`, `data` grouped by office | 200, 400, 401, 403, 500 |
| `GET /reports/registrar` | Optional query: `format=csv`, `json`, or `xml` | Download attachment containing `REGISTRAR_REPORT_FIELDS` | 200, 400, 401, 403, 500 |
| `GET /holidays/<year>` | Path: `year` | `success`, `country`, `year`, `count`, `holidays` | 200, 400, 401, 503 |
| `POST /deadline` | JSON: `start_date`, `working_days` | `success`, `start_date`, `working_days`, `deadline`, `country`, `calendar` | 200, 400, 401, 403, 503 |
| `GET /verify/<token>` | Path: signed `token` | `success`, `verified`, `data` verification record | 200, 400, 403, 404, 500 |


