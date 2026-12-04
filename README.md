# TrackBack starter

## Run on Windows
1. Install Python 3.10+.
2. Open this folder in VS Code.
3. In the terminal run:
   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   python app.py
   ```
4. Open http://127.0.0.1:5000

The first run creates a local SQLite database. PostgreSQL and cloud deployment are later setup steps.

## Current starter features
- Register and log in
- Create lost and found reports
- Browse reports and search by item title

## Still to build
- PostgreSQL configuration and testing
- Category/location filters
- Item detail pages and ownership claims
- Admin review dashboard
- Image uploads, automated tests and security hardening
- Render deployment

This is a starter, not a finished production system. Test it before presenting it as working.
