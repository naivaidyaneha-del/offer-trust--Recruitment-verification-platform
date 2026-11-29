# Offer Trust — System Architecture

## Logical Architecture (5 Connected Services)

```mermaid
flowchart TB
    Users["Candidates / HR / Companies / Admins / Public Verifiers"] --> WebApp["Django Web Application and DRF API v1"]

    subgraph Services["Connected Verification Services"]
        Intel["1. Document Intelligence Engine (PyMuPDF + Optional Tesseract + Regex)"]
        DupRisk["2. Duplicate and Explainable Risk Engine (SHA-256 + RapidFuzz + Rules)"]
        Issuer["3. Company and HR Authority Service (CIN Validator + RBAC)"]
        Passport["4. Digital Offer Passport Generator (Ed25519 + QRCode)"]
        VaultTrust["5. Salary Consent Vault and Evidence Trust Registry"]
    end

    WebApp --> Intel
    Intel --> DupRisk
    WebApp --> Issuer
    Issuer --> Passport
    WebApp --> VaultTrust

    DupRisk --> DB["MySQL or SQLite Database (15 Models)"]
    Passport --> DB
    VaultTrust --> DB
    Intel --> PrivateStore["Private Storage (private_media and private_keys)"]
    Passport --> PrivateStore
```

## Verification Decision Flow

```mermaid
flowchart TD
    Upload["Upload Offer PDF"] --> Extract["Extract Document Info via PyMuPDF"]
    Extract --> Hash["Generate SHA-256 Fingerprint"]
    Hash --> Dup["Check Exact Duplicate and RapidFuzz Similarity"]
    Extract --> Comp["Check Company Identity and Recruiter Domain"]
    Extract --> Risk["Run Explainable Rule-Based Risk Signals (0 to 100)"]
    Comp --> HRReq["Request Authorized HR Confirmation"]
    Dup --> ReviewFlag["Separate Duplicate Alert (No Auto Fraud Label)"]
    Risk --> ReviewFlag
    HRReq --> Decision{"Authorized HR Confirmed?"}
    Decision -->|"Yes"| Verified["Offer Status: Issuer Verified"]
    Verified --> Sign["Generate Ed25519 Signed Offer Passport + QR"]
    Decision -->|"Pending or Uncertain"| NeedsReview["Needs Review / Pending HR"]
    Decision -->|"Disputed"| Disputed["Disputed by Issuer + Fraud Center Option"]
```

## Security Boundaries

- **Private Document Storage**: Offer PDFs and case evidence live in `private_media/` outside public static/media serving; downloads pass through RBAC views that log `AuditEvent` entries.
- **Cryptographic Signing**: Digital Offer Passports use persistent Ed25519 keys stored in `private_keys/` and sign canonical JSON receipts excluding salary or PDF data.
- **Database Support**: Configured for MySQL via `PyMySQL` (`DB_ENGINE=mysql`) with SQLite (`DB_ENGINE=sqlite`) for zero-setup hackathon testing.
