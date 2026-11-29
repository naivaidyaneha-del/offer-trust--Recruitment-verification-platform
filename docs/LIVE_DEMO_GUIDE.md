# Offer Trust — 3-Minute Live Demo Script

## Preparation Before Going on Stage

1. Start the Django server:
   ```powershell
   python manage.py runserver
   ```
2. Open `http://127.0.0.1:8000/` in your browser.
3. Have a second browser window/incognito tab or phone ready to demonstrate opening the public QR verification link.

## Synthetic Demo Accounts (`OFFER_TRUST_DEMO_MODE=True`)

- **Candidate:** `aarav.sharma@demo.offertrust.local` (`DemoPass@2026!`)
- **Authorized HR (Veridian Tech Solutions):** `priya.nair@veridiantech.demo` (`DemoPass@2026!`)
- **Authorized HR (AetherFin Analytics):** `rohan.mehta@aetherfin.demo` (`DemoPass@2026!`)
- **Company Rep (Veridian):** `company.admin@veridiantech.demo` (`DemoPass@2026!`)
- **Platform Admin:** `admin@offertrust.local` (`AdminPass@2026!`)

---

## Scene-by-Scene Demo Walkthrough (3 Minutes)

### Scene 1 — Candidate Receives a Suspicious Offer (30s)
1. Click **Sign In** → select **Aarav Sharma (Candidate)** via the Demo Accounts switcher.
2. On the Candidate Dashboard, point out the **Hackathon Demo Kit** banner and download **Demo A: Suspicious Offer**.
3. Go to **Upload Offer PDF** and upload `DEMO_A_Suspicious_Offer.pdf`.

### Scene 2 — Document Intelligence, Explainable Risk & Duplicate Check (40s)
1. Show the extracted fields (Company: *Veridian Tech Solutions Pvt Ltd*, Role: *Cloud Software Engineer*, CTC: *INR 14,50,000 per annum*, Recruiter Email: `recruitment.veridian@gmail.com`).
2. Highlight the **Offer Risk Analysis** card:
   - `+20` Recruiter email uses public webmail (`gmail.com`) instead of `veridiantech.demo`.
   - `+25` Document contains a recruitment fee demand (`Rs. 4,500 refundable security deposit via UPI`).
   - `+25` No authorized HR confirmation yet.
   - Explicitly point out the disclaimer: *Risk signals are explainable indicators, not automated fraud rulings.*
3. Upload `DEMO_A_Suspicious_Offer.pdf` a second time to show the **Separate Duplicate / Template Similarity Alert** (`EXACT_SHA256`, 100% match) without inflating the fraud score.

### Scene 3 — Legitimate Offer & Authorized HR Confirmation (30s)
1. Download **Demo B: Legitimate Offer** (`DEMO_B_Legitimate_Offer.pdf`) and upload it as Aarav.
2. Notice clean extraction (`priya.nair@veridiantech.demo`, zero fee demands, matched company *Veridian Tech Solutions Pvt Ltd*).
3. Click **Send to Authorized HR Queue**.
4. Sign out and sign in as **Priya Nair (HR — Veridian Tech Solutions)**.
5. Open the pending offer in the **HR Verification Queue** and click **Confirm & Issue Offer Passport**.

### Scene 4 — Signature Moment: Digital Offer Passport QR (40s)
1. Show the newly minted **Digital Offer Passport** (`OT-PASS-2026-...`) with QR code, Ed25519 signature, and document SHA-256 fingerprint.
2. Click **Open Public Page** (or open `/verify/<token>/` in a logged-out incognito window).
3. Show judges that the public verification page proves **Valid & Issuer Confirmed + Ed25519 Signature Valid** while exposing **zero salary figures, zero candidate PII, and zero downloadable PDFs**.

### Scene 5 — Privacy-First Salary Vault & Trust Registry (40s)
1. Sign back in as **Aarav Sharma** → open **Salary Vault**.
2. Show the newly employer-confirmed compensation record and create a Consent Grant for `rohan.mehta@aetherfin.demo` sharing only `annual_ctc`, `job_role`, and `employer_confirmation_status`.
3. Optionally demonstrate revoking a grant in one click or logging in as Rohan Mehta to view the shared fields (while unauthorized users receive HTTP 403).
4. Switch to **Platform Admin** (`admin@offertrust.local`) → open **Admin Oversight** to show live Chart.js analytics, CIN verification, Fraud Case investigation with evidence, and the immutable Audit Trail.
