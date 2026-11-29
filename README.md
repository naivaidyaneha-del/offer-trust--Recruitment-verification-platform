# OFFER TRUST — Recruitment Verification & Digital Offer Passport Platform

**Tagline:** *Verify Before You Trust.*  
**Philosophy:** *Verify at the source. Explain every warning. Protect candidate privacy.*

Offer Trust is a full-stack recruitment fraud-prevention and digital trust platform built with Python, Django, Django REST Framework, PyMuPDF, RapidFuzz, `qrcode`, `cryptography` (Ed25519), Bootstrap 5, and Chart.js — supporting both MySQL (via `PyMySQL`) and SQLite.

---

## Core Innovations

1. **AI-Assisted Offer Intelligence (`verification/services/offer_intelligence.py`)**
   - Validates PDF signatures (`%PDF-`) and stores documents privately outside public static/media paths.
   - Extracts company name, candidate name, job designation, annual CTC, offer/joining dates, offer reference number, and recruiter email via `PyMuPDF` (with optional `Tesseract` OCR fallback if installed on the host).
   - Never silently invents missing fields — marks missing/uncertain values honestly and checks date/name consistency.
2. **Separate Duplicate & Similarity Detection (`verification/services/duplicate_detector.py`)**
   - Exact byte-level SHA-256 fingerprint matching.
   - Fuzzy template similarity detection using `RapidFuzz` (`token_set_ratio`).
   - Matching offer reference metadata checks.
   - Kept strictly separate from the fraud risk score so duplicates trigger review rather than automatic fraud labels.
3. **Explainable Fraud Risk Engine (`verification/services/risk_engine.py`)**
   - Transparent rule-based points (0–100 cap): unverified company (`+20`), email domain mismatch/webmail (`+20`), recruitment payment/fee demand (`+25`), missing authorized HR confirmation (`+25`), and document metadata conflicts (`+15`).
   - Displays plain-English explanations, verification checklist, recommended next action, and clear statistical disclaimers.
4. **Digital Offer Passport (`verification/services/passport_service.py`)**
   - Issued **only** after an authorized company HR representative confirms an offer.
   - Generates a unique Passport ID, Ed25519 cryptographically signed canonical receipt, and QR code pointing to `/verify/<token>/`.
   - Public verification checks live revocation, expiration, and cryptographic signature while revealing **zero salary data, candidate PII, or PDF files**.
   - Public verification supports opt-in, in-browser camera scanning where supported; camera frames are decoded locally and manual Passport ID/token lookup remains available.
5. **Privacy-First Salary Vault (`vault/services.py`)**
   - Stores employer-confirmed compensation privately.
   - Candidates create recipient-email-restricted, field-scoped, time-limited, and instantly revocable `ConsentGrant` links with server-side RBAC and full audit logging.
6. **Evidence-Based Trust Registry (`trust_registry/services.py`)**
   - Candidates report suspicious offers with SHA-256 fingerprinted private evidence.
   - Strictly separates unverified allegations from Admin-reviewed verified warnings, guarantees companies a right-of-reply, and supports formal appeals and periodic reviews.

The floating Offer Trust Assistant also supports optional browser speech input and spoken replies. Microphone access is requested only when the user activates voice input.

---

## Quick Start (Zero-Setup Local SQLite Mode)

```powershell
pip install -r requirements.txt
Copy-Item .env.example .env
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Visit `http://127.0.0.1:8000/`.
The development environment enables demo conveniences explicitly and generates a temporary random signing key when none is set. For production, set a unique `DJANGO_SECRET_KEY` (at least 50 characters), `DJANGO_DEBUG=False`, and `OFFER_TRUST_DEMO_MODE=False`; startup fails if these production requirements are not met.

## MySQL Database Setup (`DB_ENGINE=mysql`)

Offer Trust integrates with MySQL using `PyMySQL` (`offer_trust/__init__.py` & `offer_trust/settings.py`).

1. Create a MySQL database and user:
   ```sql
   CREATE DATABASE offer_trust_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   CREATE USER 'offer_trust_user'@'localhost' IDENTIFIED BY 'your_strong_mysql_password';
   GRANT ALL PRIVILEGES ON offer_trust_db.* TO 'offer_trust_user'@'localhost';
   FLUSH PRIVILEGES;
   ```
2. Copy `.env.example` to `.env` and configure:
   ```env
   DB_ENGINE=mysql
   DB_NAME=offer_trust_db
   DB_USER=offer_trust_user
   DB_PASSWORD=your_strong_mysql_password
   DB_HOST=127.0.0.1
   DB_PORT=3306
   ```
3. Run migrations and seed demo data:
   ```powershell
   python manage.py migrate
   python manage.py seed_demo
   python manage.py runserver
   ```

---

## Running the Automated Test Suite

```powershell
python manage.py test tests
```

The test suite verifies authentication, all four role permissions, PDF validation & intelligence extraction, SHA-256 and RapidFuzz duplicate detection, rule-based risk signals, CIN validation, HR confirmation & dispute workflows, Ed25519 Digital Offer Passport QR verification and revocation, Salary Vault RBAC/expiry/revocation, Fraud Registry allegations vs verified findings, appeals, and DRF REST API endpoints.

---

## Key Documentation & Diagrams

- [ER Diagram (15 Models)](docs/diagrams/er-diagram.md)
- [System Architecture & Verification Logic](docs/diagrams/system-architecture.md)
- [Data Flow Diagrams (Level 0 & Level 1)](docs/diagrams/dfd-diagrams.md)
- [Hackathon Presentation & Pitch Guide](docs/HACKATHON_PRESENTATION.md)
- [3-Minute Live Demo Script](docs/LIVE_DEMO_GUIDE.md)
