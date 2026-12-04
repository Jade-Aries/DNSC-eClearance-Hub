# DNSC e-Clearance Hub

Flask/SQLite integration hub for Registrar, Library, Accounting, and Student Affairs clearance records.

## Setup

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Set real development values in `.env`. Never commit `.env` or production secrets.
The default SQLite database is `docufiles/DNSC_eClearance_Hub.sqlite3`; set
`SQLITE_DATABASE_PATH` to use another existing database file.

Student submissions start a five-working-day deadline;
the submission day is Day 0, and weekends and Philippine public holidays are
excluded.

## Run

Start the mock Registrar API in one terminal:

```powershell
python registrar_mock_api.py
```

Start the Hub in another:

```powershell
python app.py
```

Flask listens on `0.0.0.0:5000`, allowing phones on the same Wi-Fi to open the system.
Set `PUBLIC_BASE_URL=http://YOUR-LAN-IP:5000` in `.env` so generated QR codes use a phone-accessible address.

For a non-debug LAN or Cloudflare deployment, run:

```powershell
pip install -r requirements.txt
.\venv\Scripts\python.exe -c "from waitress import serve; from app import app; serve(app, host='0.0.0.0', port=5000)"
```

For a Cloudflare Quick Tunnel, start the app first, then run
`cloudflared tunnel --url http://127.0.0.1:5000` in another terminal. Set the
generated HTTPS URL as `PUBLIC_BASE_URL` and restart the app so secure cookies
and QR links use the public HTTPS address. Quick Tunnel URLs are temporary.

Run the scheduled import/report job:

```powershell
python automation.py
```

Use `python library_importer.py` or `python accounting_importer.py` for dry-run or manual imports.

## API

The Hub API is documented in [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md). QR tokens can be verified at `GET /api/v1/verify/<token>`.
Registrar staff and admins can download clearance reports as CSV, JSON, or XML
from `/api/v1/reports/registrar?format=<csv|json|xml>`.

## Tests

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Project Team

| Role | Member |
| :--- | :--- |
| **Project Lead / Solution Architect** | Red Laurence B. Tio |
| **API Developer** | Tristan James Cabrera |
| **Data Integration Engineer** | Jade Aries S. Gonzales |
| **Security Engineer** | Rio Kate F. Mancia |
| **Front-end / QA Developer** | Myka D. Maningo |