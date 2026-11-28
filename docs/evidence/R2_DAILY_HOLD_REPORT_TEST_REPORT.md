# R2 – Daily HOLD Report Test Report

**Project:** DNSC e-Clearance Hub  
**Date:** November 24, 2026  
**Requirement:** R2 – Scheduled Daily HOLD Report  
**Status:** Completed

## 1. Objective

Generate a daily CSV report of students with HOLD clearance records,
grouped by office, and automatically execute the report every day
at 8:00 AM.

## 2. Implementation

Files and components:
- `hold_report.py` – Retrieves HOLD records and generates CSV reports.
- `automation.py` – Includes daily HOLD report generation in the main automation workflow.
- Windows Task Scheduler – Runs `hold_report.py` daily.
- `reports/` – Stores generated CSV reports.

## 3. Report Features

- Retrieves clearance records with status HOLD.
- Groups records by office.
- Calculates the number of HOLD records.
- Masks student identification numbers.
- Exports CSV using UTF-8 with BOM.
- Uses timestamped report filenames.
- Records report generation date and time.

## 4. Verified Database Results

Test date: November 24, 2026

| Office | HOLD Records |
|---|---:|
| Accounting | 21 |
| Library | 14 |
| Registrar | 0 |
| Student Affairs | 0 |
| Total | 35 |

CSV verification:
- Total CSV data rows: 37
- Student records: 35
- Masked student IDs: 35
- Unmasked student IDs: 0

## 5. Windows Task Scheduler Configuration

Task name: DNSC Daily HOLD Report

- Trigger: Daily
- Start time: 8:00 AM
- Next scheduled run: November 25, 2026, 8:00 AM
- Python executable: Project virtual environment
- Script: `hold_report.py`
- Working directory: Project root

## 6. Execution Evidence

| Test | Result |
|---|---|
| Python syntax compilation | PASSED |
| Direct HOLD report generation | PASSED |
| Database retrieval | PASSED |
| CSV export | PASSED |
| Student ID masking | PASSED |
| Daily trigger configuration | VERIFIED |
| November 23 scheduled report | VERIFIED |
| November 24 manual task execution | PASSED |
| Task Scheduler last result | 0 – SUCCESS |
| November 24 generated CSV | VERIFIED |

Verified report files:
- `hold_report_20261123_080002.csv`
- `hold_report_20261124_125302.csv`
- `hold_report_20261124_125546.csv`

## 7. Limitations

- Task Scheduler Operational event history is disabled because enabling it requires administrator privileges.
- The existing task uses interactive logon under the Windows account.
- Continued monitoring is recommended to ensure future daily executions succeed.

## 8. Conclusion

The daily HOLD report generator is implemented and the existing
Windows scheduled task is configured for execution every day at
8:00 AM.

A scheduled report dated November 23, 2026, was verified.
A manual scheduled-task execution on November 24, 2026, returned
LastTaskResult 0 and generated a new CSV report.

R2 is assessed as COMPLETED based on the implementation and
available execution evidence.
