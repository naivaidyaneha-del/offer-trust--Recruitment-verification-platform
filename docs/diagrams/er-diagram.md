# Offer Trust — Entity Relationship (ER) Diagram

This ER diagram documents all 15 database models implemented across `core`, `verification`, `vault`, and `trust_registry`.

```mermaid
erDiagram
    User ||--o| CandidateProfile : has
    User ||--o| HRProfile : has
    User ||--o{ Company : owns
    User ||--o{ Offer : submits
    User ||--o{ ConsentGrant : creates
    User ||--o{ FraudCase : reports
    User ||--o{ Evidence : uploads
    User ||--o{ Appeal : submits
    User ||--o{ AuditEvent : performs
    User ||--o{ Notification : receives

    Company ||--o{ HRProfile : employs
    Company ||--o{ Offer : receives
    Company ||--o{ FraudCase : referenced_in

    HRProfile ||--o{ Offer : verifies

    Offer ||--o{ OfferDocument : contains
    Offer ||--o{ VerificationEvent : logs
    Offer ||--o| OfferPassport : generates
    Offer ||--o| CompensationRecord : populates
    Offer ||--o{ FraudCase : linked_to

    CompensationRecord ||--o{ ConsentGrant : authorizes

    FraudCase ||--o{ Evidence : attaches
    FraudCase ||--o{ Appeal : receives

    User {
        bigint id PK
        string email UK
        string full_name
        string role
        boolean is_demo_account
    }
    Company {
        bigint id PK
        string name
        string cin_number
        string official_domain
        string verification_status
        string mca_check_status
    }
    HRProfile {
        bigint id PK
        bigint user_id FK
        bigint company_id FK
        string official_email
        string authority_status
    }
    Offer {
        bigint id PK
        bigint candidate_id FK
        bigint company_id FK
        bigint assigned_hr_id FK
        string verification_status
        int risk_score
        string risk_band
        string duplicate_status
    }
    OfferDocument {
        bigint id PK
        bigint offer_id FK
        string sha256_hash
        string safe_filename
        string extraction_method
    }
    OfferPassport {
        bigint id PK
        bigint offer_id FK
        string passport_id UK
        string verification_token UK
        string issuer_confirmation_status
        text cryptographic_signature
        datetime expires_at
    }
    CompensationRecord {
        bigint id PK
        bigint candidate_id FK
        bigint offer_id FK
        string annual_ctc_display
        boolean employer_confirmed
    }
    ConsentGrant {
        bigint id PK
        bigint compensation_record_id FK
        string recipient_email
        string access_token UK
        datetime expires_at
        boolean is_revoked
    }
    FraudCase {
        bigint id PK
        string case_number UK
        bigint reporter_id FK
        bigint company_id FK
        string allegation_status
        boolean public_warning_published
    }
```

## Model Inventory (15 Models)

1. `core.User` — Role-scoped accounts (`CANDIDATE`, `HR`, `COMPANY`, `ADMIN`).
2. `core.CandidateProfile` — Candidate metadata and DPDP acknowledgment.
3. `core.Company` — Corporate identity, domain, CIN, and verification state.
4. `core.HRProfile` — Authorized HR membership tied to verified companies.
5. `core.AuditEvent` — Immutable audit log for uploads, downloads, views, and rulings.
6. `core.Notification` — In-app workflow alerts.
7. `verification.Offer` — Extracted recruitment offer record, risk band, and status.
8. `verification.OfferDocument` — Privately stored PDF, SHA-256 fingerprint, text, and checks.
9. `verification.VerificationEvent` — Chronological verification timeline.
10. `verification.OfferPassport` — Ed25519-signed Digital Offer Passport and QR verification record.
11. `vault.CompensationRecord` — Employer-confirmed private compensation entry.
12. `vault.ConsentGrant` — Recipient-specific, field-scoped, time-limited, revocable permission.
13. `trust_registry.FraudCase` — Evidence-backed allegation and investigation record.
14. `trust_registry.Evidence` — Privately stored supporting file with SHA-256 hash.
15. `trust_registry.Appeal` — Formal correction or retraction request reviewed by Admins.
