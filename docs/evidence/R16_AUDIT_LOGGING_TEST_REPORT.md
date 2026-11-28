# R16 – Audit Logging and Data Masking Test Report

**Project:** DNSC e-Clearance Hub
**Date:** November 24, 2026
**Status:** Partially completed

## 1. Objective

Document implementation and testing of audit logging, clearance sign-off tracking, administrative audit-log access, and student ID masking.

## 2. Implemented Features

- Audit logging for clearance record creation.
- Audit logging for clearance status updates.
- Explicit `CLEARANCE_SIGNED_OFF` events in the web staff route and API route.
- Duplicate sign-off prevention when a record is already CLEARED.
- Transaction-based audit inserts.
- Admin-only audit-log viewer.
- Student ID masking in the audit-log table.

## 3. Verified Test Results

| Test | Result | Evidence |
|---|---|---|
| Web route records status update | Passed | Mock route test |
| Web route records sign-off for CLEARED | Passed | Mock route test |
| Web route does not sign off HOLD | Passed | Mock route test |
| API records status update | Passed | Mock API test |
| API records sign-off for CLEARED | Passed | Mock API test |
| API prevents duplicate sign-off | Passed | Mock API test |
| API transaction commits on tested paths | Passed | Mock API tests |
| Python syntax compilation | Passed | `py_compile app.py api.py` |
| Admin-only audit viewer access | Previously passed | Earlier route access test |
| Student ID masking | Previously passed | Earlier template rendering test |

## 4. Sign-off Logic

Both routes use the following condition:

`if new_status == "CLEARED" and old_status != "CLEARED":`

This records a sign-off only when a record transitions into CLEARED, preventing repeated sign-off events when it is already CLEARED.

## 5. Limitations

- The recent route tests used mocked database connections. They do not prove behavior against the production database.
- Full audit coverage for all relevant administrative operations still needs review.
- Sensitive information in free-text audit details needs further review.
- Controlled database integration testing and final screenshots are still required.

## 6. Overall Assessment

R16 is **Partially completed**. Core audit logging, explicit sign-off events, duplicate prevention, admin-only viewing, and student ID masking have been implemented and locally tested. Production database verification and broader audit/masking coverage remain outstanding.

## 7. Files Involved

- `app.py`
- `api.py`
- `templates/audit_logs.html`
- `docs/evidence/R16_AUDIT_LOGGING_TEST_REPORT.md`

