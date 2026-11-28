# R6 – Philippine Holidays API and Working-Day Deadline Test Report

**Test Date:** November 26, 2026  
**Requirement:** R6 – Philippine Holidays API and Deadline Calculation  
**Current Status:** Partially completed

## 1. Implementation

The project includes `holiday_service.py`, which retrieves Philippine public holidays from the Nager.Date API.

Implemented functions:
- `get_public_holidays(year)`
- `is_working_day(check_date)`
- `calculate_deadline(start_date, working_days)`
- `count_working_days(start_date, end_date)`

The following endpoints were added to `api.py`:

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/v1/holidays/<year>` | Retrieve Philippine public holidays |
| POST | `/api/v1/deadline` | Calculate a deadline using working days |

Holiday lookup requires authentication. Deadline calculation is restricted to staff and administrators.

## 2. External API Verification

The Philippine holiday API was tested for 2026.

Results:
- HTTP status: 200
- Country code: PH
- Total holidays returned: 18
- All returned holiday records were classified as Public.

Sample verified holidays:
- January 1, 2026 – New Year's Day
- April 2, 2026 – Maundy Thursday

## 3. Holiday Service Tests

Command:

`python -m unittest tests.test_holiday_service -v`

Results:
- 10 tests passed
- 0 failures
- 0 errors

Verified:
- Weekdays are recognized as working days.
- Saturdays and Sundays are excluded.
- Public holidays are excluded.
- Deadline calculations skip weekends and holidays.
- Working-day counts are correct.
- Invalid and negative inputs are rejected.

## 4. API Tests

Command:

`python -m unittest tests.test_holiday_api -v`

Results:
- 15 tests passed
- 0 failures
- 0 errors

Verified:
- Unauthenticated requests receive HTTP 401.
- Students cannot calculate deadlines (HTTP 403).
- Authenticated users can retrieve holiday data.
- Staff can calculate deadlines.
- Invalid dates and negative working days are rejected.
- Boolean working-day values are rejected.
- Unexpected JSON fields are rejected.
- Invalid holiday years are rejected.

The API tests use mocked holiday and deadline responses where appropriate.

## 5. Deadline Calculation Verification

A five-working-day deadline beginning November 23, 2026 was calculated as December 1, 2026.

November 30, 2026 is excluded as a Philippine public holiday.

A separate working-day count from November 23 through November 30 returned four working days.

## 6. Application Verification

Verified:
- `api.py` and `holiday_service.py` passed Python compilation.
- Flask registered both new API routes.
- Authentication and role restrictions were tested using Flask's test client.
- No clearance records or database schema were modified during these tests.

## 7. Outstanding Work

The holiday service and API endpoints are implemented and tested. However:

- The `clearance_submissions` table is now visible in Supabase; an actual student submission and read-back through the app still need live verification.
- End-to-end testing with actual clearance-processing records remains pending.
- Additional monitoring and fallback behavior for external holiday API outages should be reviewed.

## 8. Conclusion

The Philippine holiday service and its two API endpoints have passed 25 automated tests.

The holiday API and deadline-calculation functionality are tested, and the student dashboard now starts and displays a persisted five-working-day deadline. Applying the schema script and verifying this flow against Supabase remain outstanding.

**Final Assessment: Partially completed.**

## 9. Live API Integration Test

A live integration test was performed on November 26, 2026 using the Flask test client and the Nager.Date Philippine holiday API.

Results:
- GET `/api/v1/holidays/2026`: HTTP 200
- Actual holiday records returned: 18
- Country: PH
- POST `/api/v1/deadline`: HTTP 200
- Start date: November 26, 2026
- Working days: 5
- Calculated deadline: December 4, 2026

Both endpoints successfully used the live holiday service. No clearance records were modified.

**Live Integration Result: PASSED.**

## 10. External API Failure Handling

An additional automated test was added to simulate an unavailable Philippine holiday service.

Result:
- Simulated holiday service failure: RuntimeError
- API response: HTTP 503 Service Unavailable
- Success indicator: false
- Application handled the failure without an unhandled exception.

**Failure Handling Test: PASSED.**

## 11. Targeted Holiday Test Suite

Command:

`.\venv\Scripts\python.exe -m unittest discover -s tests -p "test_holiday*.py" -v`

Targeted results on November 26, 2026:
- Holiday API tests: 15 passed
- Holiday service tests: 10 passed
- Total: 25 passed
- Failures: 0
- Errors: 0

**Targeted Holiday Test Result: PASSED.**

## 12. Student Submission Deadline Integration

The student dashboard now offers a clearance submission action. The Hub records
the submission date in Philippine time and calculates a deadline five working
days later, treating the submission date as Day 0. The submission and deadline
are returned in the student-clearance API response and displayed on the dashboard.

The `clearance_submissions_schema.sql` script has been applied and the table is
visible in Supabase. Automated tests use mocked database connections; live
verification that a student submission is inserted and read back by the app
remains required.
