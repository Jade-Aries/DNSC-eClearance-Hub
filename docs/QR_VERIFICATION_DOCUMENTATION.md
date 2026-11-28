# DNSC e-Clearance Hub QR Verification Documentation



## 1. Overview



The DNSC e-Clearance Hub QR Verification System provides a mechanism for verifying the authenticity and current status of clearance records using QR codes.



Authorized administrators and staff can generate QR codes and printable clearance slips for existing clearance records. Scanning the QR code opens a public verification page that displays the clearance record's verification status.



The system uses signed, time-limited verification tokens stored in the SQLite database.



### Objectives



- Provide a convenient method for verifying clearance records.

- Reduce reliance on manually checking printed clearance documents.

- Allow authorized personnel to generate QR codes.

- Restrict QR generation and printable slips according to user roles and office assignments.

- Provide a public verification page without requiring authentication.



### Technology



- Python

- Flask

- SQLite

- Python `secrets` module

- `qrcode` library

- Pillow

- HTML and CSS



---



## 2. System Architecture



The QR verification system consists of the following components:



1\. QR Verification Module (`qr\_verification.py`)

2\. QR Verification Database Table (`clearance\_verifications`)

3\. QR Image Generation Route (`/clearance/<record\_id>/qr`)

4\. Printable Clearance Slip Route (`/clearance/<record\_id>/slip`)

5\. Public Verification Route (`/verify/<token>`)

6\. Public Verification API (`/api/v1/verify/<token>`)

7\. QR Verification Templates



### Process Flow



1\. An authorized administrator or staff member opens a clearance record.

2\. The system checks the user's role and office authorization.

3\. The system creates or retrieves the record's verification token.

4\. The verification URL is generated.

5\. A QR code containing the verification URL is generated.

6\. The QR code can be downloaded or included in the printable clearance slip.

7\. A person scans the QR code.

8\. The browser opens the public verification page.

9\. The system checks the token against the database.

10\. The verification page or API displays the record's validity and clearance information.



---



## 3. Database Schema



### Table: `clearance\_verifications`



This table stores QR verification tokens associated with clearance records.



| Column | Data Type | Description |

|---|---|---|

| id | BIGSERIAL | Primary key |

| clearance\_record\_id | BIGINT | Associated clearance record |

| verification\_token | VARCHAR(128) | Unique verification token |

| created\_at | TIMESTAMPTZ | Token creation timestamp |

| revoked | BOOLEAN | Indicates whether the token has been revoked |



### Constraints



- Primary key on `id`.

- Unique constraint on `clearance\_record\_id`.

- Unique constraint on `verification\_token`.

- Foreign key references `clearance\_records(id)`.

- Deleting the associated clearance record deletes its verification record.



### Index



An index is created on `verification\_token` to support token lookup.



### SQL Schema



The schema is defined in:



`qr\_verification\_schema.sql`


---

## 4. Verification Token Generation

### Function

`generate_verification_token(clearance_record_id)`

Location:

`qr_verification.py`

The function signs the clearance record ID and a random nonce with Flask's secret key using `itsdangerous`.

The generated token is stored as the unique identifier for public verification. Tokens expire after
`QR_TOKEN_MAX_AGE` seconds, defaulting to 30 days.

### Token Management

Function:

`create_verification_token(clearance_record_id)`

The function performs the following operations:

1. Searches for an existing verification token associated with the clearance record.
2. Returns the existing token if it has not been revoked.
3. Generates a new token if no token exists or the previous token has been revoked.
4. Inserts or updates the verification record.
5. Resets the revoked status to `FALSE` when a token is reissued.
6. Commits the database transaction.
7. Rolls back the transaction if an error occurs.

The function ensures that an active clearance record reuses its existing token instead of generating a new token every time its QR code is requested.

---

## 5. QR Code Image Generation

### Function

`generate_qr_image(verification_url)`

Location:

`qr_verification.py`

The function generates a QR code containing the public verification URL.

### Configuration

| Setting | Value |
|---|---|
| Error correction | Medium |
| Box size | 10 |
| Border | 4 |
| Foreground | Black |
| Background | White |
| Output format | PNG |

The QR image is generated in memory using `BytesIO`.

The image is returned as a PNG file without requiring permanent image storage on the server.

---

## 6. QR Code Generation Endpoint

### Endpoint

`GET /clearance/<record_id>/qr`

### Description

Generates and downloads a QR code image for a specific clearance record.

### Authentication

Login is required.

### Authorization

- Admin: Can generate QR codes for clearance records across offices.
- Staff: Can generate QR codes only for records belonging to their assigned office.
- Student: Not authorized.

### Process

1. Checks whether the user is authenticated.
2. Verifies that the user is an administrator or staff member.
3. Checks office-level authorization for staff.
4. Confirms that the clearance record exists and is accessible.
5. Creates or retrieves the verification token.
6. Constructs the public verification URL.
7. Generates the QR code image.
8. Returns the image as a downloadable PNG file.

### URL Configuration

The system uses the `PUBLIC_BASE_URL` environment variable when configured.

If the environment variable is empty, the system uses the current request's root URL.

For production deployment, `PUBLIC_BASE_URL` should contain the publicly accessible HTTPS domain of the application.

### Response

Content type:

`image/png`

The generated filename follows this format:

`clearance_qr_<record_id>.png`

---

## 7. Printable Clearance Slip

### Endpoint

`GET /clearance/<record_id>/slip`

### Description

Generates a printable clearance slip containing student information, clearance information, and a QR code for public verification.

### Authentication

Login is required.

### Authorization

- Admin: Can access clearance slips across offices.
- Staff: Can access clearance slips only for records belonging to their assigned office.
- Student: Not authorized.

### Information Displayed

The printable clearance slip contains:

- DNSC e-Clearance Hub identification
- Official Clearance Record heading
- Student name
- Student ID
- Program
- Year level
- Clearance office
- Clearance status
- Last updated date
- QR code for verification
- Print button

The clearance reason is not displayed on the printable slip.

### Printing

The slip uses print-specific CSS formatting intended for A4 paper.

The user can print the slip through the browser's print interface.

---

## 8. Public Verification Endpoint

### Endpoint

`GET /verify/<token>`

### Description

Allows the public to verify a clearance record using its QR verification token.

### Authentication

Authentication is not required.

### Verification Process

1. Receives the verification token from the URL.
2. Searches the verification database.
3. Joins the verification record with the associated clearance record and office.
4. Checks whether the token exists.
5. Checks whether the token has been revoked.
6. Displays the appropriate verification result.

### Verification Results

#### Valid Token

Displays:

- Verification status
- Clearance status
- Clearance office
- Last updated date

#### Invalid Token

Displays:

`Invalid verification code.`

#### Revoked Token

Displays:

`This verification code has been revoked.`

---

## 9. Security Features

The QR Verification System incorporates the following security measures:

### Random Token Generation

Verification tokens are generated using Python's cryptographically secure `secrets` module.

### Unique Tokens

Database constraints prevent duplicate verification tokens.

### Authentication

QR generation and printable clearance slip routes require an authenticated user session.

### Role-Based Access Control

Only administrators and authorized staff can generate QR codes and printable clearance slips.

### Office-Level Authorization

Staff members are restricted to clearance records belonging to their assigned office.

### Parameterized SQL Queries

Database queries use parameterized SQL to reduce SQL injection risks.

### Token Revocation

Verification tokens can be marked as revoked in the database.

Revoked tokens are rejected by the public verification endpoint.

### Privacy

The public verification page displays limited clearance information and does not expose the student's clearance reason.

### HTTPS Deployment

Production deployment should use HTTPS to protect verification URLs and user communications.

---

## 10. Testing and Validation

The following tests have been conducted during local development:

| Test | Result |
|---|---|
| Python syntax compilation | Passed |
| Verification token generation | Passed |
| Verification token database creation | Passed |
| QR image generation | Passed |
| QR image endpoint response | Passed |
| PNG image signature validation | Passed |
| Invalid token verification | Passed |
| Valid token verification | Passed |
| Printable clearance slip rendering | Passed |
| QR image embedded in clearance slip | Passed |
| Admin QR access | Passed |
| Authorized staff access | Passed |
| Unauthorized staff office access | Passed |
| Student access restriction | Passed |
| Printable slip browser preview | Passed |
| A4 print layout inspection | Passed |

Testing was conducted locally using the Flask application and its test environment.

Production deployment and publicly accessible HTTPS verification should be tested separately.

---

## 11. Installation Requirements

The QR verification system requires the following Python packages:

- `qrcode`
- `Pillow`

Install dependencies using:

```powershell
.\venv\Scripts\python.exe -m pip install qrcode Pillow
```

The database schema must also be applied before using QR verification functionality.

---

## 12. Configuration

### Environment Variable

| Variable | Description |
|---|---|
| `PUBLIC_BASE_URL` | Publicly accessible base URL used when constructing verification links |

Example configuration:

```env
PUBLIC_BASE_URL=https://your-domain.example
```

The example domain must be replaced with the actual deployment domain.

For local development, the system can fall back to the request URL root.

---

## 13. Limitations and Future Improvements

Potential improvements include:

Hashing verification tokens before storing them in the database.

Implementing a dedicated token revocation interface.

Adding more comprehensive token revocation tests.

Recording QR generation and verification activity in audit logs.

Adding deployment-specific HTTPS verification tests.

Improving public verification page styling.

Adding automated QR scanning tests.

Adding configurable verification expiration policies if required.

The current implementation uses randomly generated tokens stored in the database. It is token-based verification and should not be described as an HMAC-signed or digitally signed QR system.

## 14. Project Files

File

Purpose

qr_verification.py

Token management and QR image generation

qr_verification_schema.sql

Database schema

app.py

QR generation, printable slip, and public verification routes

templates/clearance_slip.html

Printable clearance slip

templates/verify_clearance.html

Public verification page

docs/QR_VERIFICATION_DOCUMENTATION.md

QR verification system documentation

## 15. Summary

The DNSC e-Clearance Hub QR Verification System enables authorized administrators and staff to generate QR codes for clearance records and produce printable clearance slips.

The QR codes provide a convenient way for the public to verify clearance information through a public verification page.

The system combines secure random token generation, database-backed verification, authentication, role-based authorization, office-level access restrictions, and token revocation support to provide a verification mechanism for the DNSC e-Clearance Hub.


