# R6 – Student API Access Control and Pagination Test Report

**Project:** DNSC e-Clearance Hub  
**Test Date:** November 24, 2026  
**Requirement:** R6 – Student API Access Control and Pagination  
**Current Status:** Functionality tested; broader integration testing remains pending.

## 1. Objective

Verify that the Students API enforces role-based access control, validates pagination parameters, supports keyword searching, and returns the expected paginated response structure.

## 2. Implementation

The Students API is implemented in `api.py`.

Endpoint:

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/v1/students` | Retrieve and search student records using pagination |

Implemented behavior:
- Requires authentication.
- Restricts access to staff and administrators.
- Validates page and size parameters.
- Accepts page numbers starting at 1.
- Restricts page size to 1–100.
- Supports keyword searching across student ID, full name, and email.
- Uses parameterized SQL queries with `ILIKE`.
- Uses SQL `LIMIT` and `OFFSET` for pagination.
- Sorts records by student ID.

The response includes `success`, `page`, `size`, `count`, and `data`.

## 3. Access-Control Tests

Tests were performed using Flask's built-in test client with synthetic session data.

| Test | Expected HTTP Status | Actual HTTP Status | Result |
|---|---:|---:|---|
| Unauthenticated request | 401 | 401 | PASS |
| Student-role request | 403 | 403 | PASS |
| Staff-role request | 200 | 200 | PASS |
| Administrator-role request | 200 | 200 | PASS |

## 4. Pagination Validation Tests

| Test | Expected HTTP Status | Actual HTTP Status | Result |
|---|---:|---:|---|
| Page number is zero | 400 | 400 | PASS |
| Page size exceeds 100 | 400 | 400 | PASS |
| Non-numeric page parameter | 400 | 400 | PASS |
| Valid page and size | 200 | 200 | PASS |

The invalid requests were rejected before the student database query was executed.

## 5. Search Tests

| Test | Expected HTTP Status | Actual HTTP Status | Result |
|---|---:|---:|---|
| Empty search parameter | 200 | 200 | PASS |
| Non-empty search with pagination | 200 | 200 | PASS |

The non-empty search test returned page 1, page size 20, and 20 records in the response. Student record contents were not included in the test output.

## 6. Implementation Verification

Source-code inspection confirmed:
- Search uses `ILIKE` for student ID, full name, and email.
- Search values are supplied as SQL parameters.
- Both search and non-search queries use `LIMIT` and `OFFSET`.
- Results are ordered by student ID.
- The API returns pagination metadata and student data in JSON format.

## 7. Test Execution Method and Safety

- Tests used Flask's built-in test client.
- Synthetic session values were used to test user roles.
- No real user login credentials were required for these test-client checks.
- No student records were modified.
- Test output was limited to response metadata to avoid exposing student information.

## 8. Summary

A total of nine distinct manually executed checks passed:

- Access-control checks: 4
- Additional pagination checks: 3
- Search checks: 2

**Total: 9 distinct checks passed.**

No failures were observed in the recorded checks.

## 9. Conclusion

The Students API successfully enforces the tested access restrictions, rejects invalid pagination parameters, accepts valid pagination requests, and supports keyword searching combined with pagination.

These results demonstrate successful functional testing of the Students API access-control, pagination, and search behavior. Broader end-to-end integration testing remains a separate activity.

**Test Result: PASSED.**

