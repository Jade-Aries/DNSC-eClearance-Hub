# Data Mapping Specification (R9)

The Registrar record is the master record. Library and Accounting records are
matched to it by `student_id`; rejected source records are written to
`import_rejections` with their source data and rejection reason.

## Registrar REST API (JSON)

| Source field | Hub target | Transformation or rule | Reject condition |
|---|---|---|---|
| `student_id` | `students.student_id` | Keep the identifier; require `YYYY-NNNNN`. | Missing, malformed, or duplicate ID. |
| `first_name`, `middle_initial`, `last_name` | `students.full_name` | Join first and last names; include the middle initial followed by a period when present. | Missing first or last name. |
| `program_code` | Validation only | Require a non-empty program code. | Missing program code. |
| `program_name` | `students.program` | Copy the official Registrar program name. | Missing program name. |
| `year_level` | `students.year_level` | Keep as an integer from 1 through 4. | Missing or out-of-range value. |
| `email` | `students.email` | Keep the official email address. | Missing or invalid email format. |
| `status` | `students.student_status` | `ENROLLED` → `Active`; `LOA` → `LOA`; `INACTIVE` → `Inactive`. | Any value outside the three accepted statuses. |

## Library XML

| XML source | Common/staging field | Transformation or clearance rule | Reject condition |
|---|---|---|---|
| `borrower@card` | `library_card` | Trim whitespace; used for duplicate-card detection. | Missing or duplicate card number. |
| `borrower/name` | `name` | Trim whitespace; retained for validation and rejection logs. | Missing name. |
| `borrower/studentNo` | `student_id` | Trim; match against the Registrar masterlist. | Missing, malformed, unknown, or duplicate student ID. |
| `borrower/program` | `program` | Trim; accept only `BSA`, `BSCRIM`, `BSED-MATH`, `BSIT`, or `BSIS`. | Missing or unrecognized program code. |
| `borrower/yearLevel` | `year_level` | Parse as an integer from 1 through 4. | Non-integer or outside 1–4. |
| `borrower/email` | `email` | Trim; require a non-empty value containing `@`. | Missing or value without `@`. |
| `borrower/lastBorrowed` | `last_borrowed` | Parse as a real calendar date. | Missing, malformed, or impossible date. |
| `borrower/unreturnedBooks` | `unreturned_books` | Parse as an integer. | Missing or non-integer count. |
| `borrower/unpaidFines` | `unpaid_fines` | Parse as a decimal amount. | Missing or malformed amount. |
| `unreturned_books`, `unpaid_fines` | `clearance_records` for Library | `CLEARED` only when both values are zero; otherwise `HOLD`. Store the counts and amount in the reason. | Any validation error above rejects the source row before clearance upsert. |

The source `program`, `year_level`, and `email` are checked against the
Registrar record but do not replace the master values.

## Accounting CSV

| CSV source column | Common/staging field | Transformation or clearance rule | Reject condition |
|---|---|---|---|
| `StudentNo` | `student_id` | Trim; match against the Registrar masterlist. | Missing, malformed, unknown, or duplicate student ID. |
| `Name` | `name` | Trim; validation only; Registrar remains authoritative. | Missing name. |
| `Term` | `term` | Trim and retain in the clearance reason. | Missing term. |
| `Assessed` | `assessed` | Remove thousands separators and parse as `Decimal`. | Invalid amount. |
| `Paid` | `paid` | Remove thousands separators and parse as `Decimal`. | Invalid amount or greater than assessed amount. |
| `Balance` | `balance` | Remove thousands separators and parse as `Decimal`; require `Assessed - Paid`. | Invalid amount or inconsistent balance. |
| `LastPaymentDate` | `last_payment_date` | Parse as a real calendar date. | Invalid date, or missing date when `Paid` is greater than zero. |
| `balance` | `clearance_records` for Accounting | `CLEARED` when balance is zero; otherwise `HOLD`. Store term and amounts in the reason. | Any validation error above rejects the source row before clearance upsert. |

## File integrity and rejection handling

Before parsing either office file, the importer verifies its HMAC-SHA256 manifest,
file hash, expected source, filename where applicable, and declared record count.
The same file hash cannot be imported twice. Invalid source records are recorded
with row data and a reason; the import run records accepted and rejected counts.
