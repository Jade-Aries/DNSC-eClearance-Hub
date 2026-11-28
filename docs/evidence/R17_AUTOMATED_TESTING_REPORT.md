# R17 – Automated Testing Evidence Report

**Project:** DNSC e-Clearance Hub  
**Test Date:** November 26, 2026  
**Requirement:** R17 – Automated Testing  
**Current Status:** Partially completed

## 1. Objective

Verify automated tests covering clearance workflows, API validation, authentication, authorization, holiday calculations, pagination, SQL injection protection, manual clearance entry, report generation, data exports, and audit log viewing.

## 2. Automated Test Files

| Test File | Number of Tests |
|---|---:|
| tests/test_audit_logs.py | 6 |
| tests/test_clearance_workflow.py | 6 |
| tests/test_holiday_api.py | 15 |
| tests/test_holiday_service.py | 10 |
| tests/test_integrity_and_qr_expiry.py | 4 |
| tests/test_manual_clearance_entry.py | 9 |
| tests/test_registrar_client.py | 6 |
| tests/test_registrar_report_api.py | 5 |
| tests/test_report_exports.py | 10 |
| tests/test_student_api_validation.py | 10 |
| tests/test_student_dashboard_error.py | 2 |
| **Total** | **83** |

## 3. Verified Test Results

Command executed:

`.\venv\Scripts\python.exe -m unittest discover -s tests -v`

Results:

- Tests run: 83
- Passed: 83
- Failures: 0
- Errors: 0

**Overall result: PASS**

The complete test suite ran successfully on November 25, 2026.

The database exception printed during the audit test was intentionally simulated to verify error handling. The corresponding test passed.

## 4. Clearance Workflow Coverage

Six automated tests verify:

1. A nonexistent student returns an unsuccessful result.
2. Clearance is granted when both Library and Accounting are CLEARED.
3. A Library HOLD results in an overall HOLD.
4. An Accounting HOLD results in an overall HOLD.
5. A missing required office results in PENDING.
6. An unrelated office HOLD does not affect the required-office clearance result.

The tests mock the database connection and do not modify actual student or clearance records.

## 5. Manual Clearance Entry Coverage

Nine automated tests verify:

1. Unauthenticated users are redirected to login.
2. Non-staff users are rejected.
3. Staff outside Student Affairs are rejected.
4. Missing required fields are rejected.
5. Invalid clearance categories are rejected.
6. Invalid clearance statuses are rejected.
7. Details exceeding 900 characters are rejected.
8. Valid entries are normalized and submitted through the API client.
9. API failures are handled.

The tests mock `HubAPIClient` and do not create actual clearance records.

## 6. Student API Validation Coverage

Six automated tests verify:

1. Reject page number zero.
2. Reject page size above 100.
3. Reject non-numeric page values.
4. Accept valid pagination parameters.
5. Verify SQL injection payloads are passed as query parameters.
6. Deny student-role access to the staff-only student listing endpoint.

The tests use a mocked database connection through `api.get_connection`, preventing access to or modification of actual PostgreSQL records.

## 7. SQL Injection Protection

The student search endpoint uses parameterized SQL with placeholders for search terms, page size, and offset.

The automated test submits the payload:

`' OR '1'='1`

It verifies that the payload is passed separately as a query parameter and is not inserted into the SQL statement.

## 8. Holiday API and Service Coverage

The holiday API and service tests cover:

- Authentication and role authorization.
- Holiday year and date validation.
- Invalid and negative working-day inputs.
- Rejection of unexpected request fields.
- Deadline calculation.
- Weekend and public holiday exclusion.
- Working-day counting.
- External holiday API failure handling.

## 9. Report Generation and Export Coverage

Ten automated tests verify the HOLD report and Registrar export modules.

**HOLD report tests:**

1. Student ID masking with a year prefix.
2. Student ID masking without a year prefix.
3. Handling of short and empty student IDs.
4. HOLD CSV generation, headers, masked identifiers, empty values, and summary totals.

**Registrar export tests:**

5. CSV export headers and student records.
6. JSON export structure and record count.
7. XML export structure and student records.
8. Generation of CSV, JSON, and XML through the combined export function.
9. Rejection of an invalid Registrar API response.
10. Rejection of invalid student records.

The tests use temporary directories and mocked Registrar API responses. The HOLD report test uses a mocked database connection. No actual student records are exported or modified.

Six Registrar API client tests verify timeout and network failure handling, 401
and 500 responses, retry after a temporary 503 response, and invalid JSON
handling. HTTP behavior is mocked; no live Registrar API credentials are used.

## 10. Audit Log Viewer Coverage

Six automated tests verify:

1. Unauthenticated users are redirected to the login page.
2. Student users are denied access to the admin audit log viewer.
3. Admin users can access the audit log viewer.
4. Audit records are retrieved and displayed.
5. Database retrieval failures are handled without an unhandled application error.
6. Short student IDs are fully masked in the audit log view.

The audit viewer tests mock the database connection. They verify access control, query behavior, error handling, and display masking without modifying actual audit records.

These tests cover the audit viewer and do not independently establish complete audit-event insertion or production database integration coverage.

## 11. Clearance Submission, Report Authorization, and Integrity Coverage

Additional tests verify:

- A student can submit only their own clearance, unexpected request fields are rejected, and a five-working-day deadline is recorded.
- Registrar staff and admins can download clearance reports as CSV, JSON, or XML; other staff and students are denied.
- Modified import files fail manifest verification and previously imported file hashes are rejected.
- Expired clearance and student QR tokens are rejected.
- Student dashboard API failures show a retry page instead of redirecting repeatedly; clearance database exceptions are logged server-side.

These tests use mocked API/database boundaries and do not replace a live integration test.

## 12. Limitations and Remaining Work

The 83 passing tests provide broader automated coverage, but additional testing is still required.

Outstanding work includes:

- Additional authentication and role-based access tests across other protected routes.
- Integration testing using an isolated test database.
- Broader verification of audit-event insertion and transaction behavior.
- Additional evidence collection for the remaining modules.

Existing interactive root-level scripts are not counted in the 83 automated tests.

## 13. Conclusion

The DNSC e-Clearance Hub currently has **83 passing automated tests**, exceeding the numerical target of 20 tests by 63 tests.

The automated suite covers clearance workflow evaluation, manual clearance entry, student API validation, parameterized SQL protection, holiday calculations, authentication, authorization, HOLD report generation, CSV, JSON and XML exports, and audit log viewing.

The audit tests add verification of admin-only access, audit record retrieval, database error handling, and student ID masking.

R17 remains classified as **Partially completed** because broader security coverage, audit-event integration verification, and isolated-database integration testing remain outstanding.
