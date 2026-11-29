# Offer Trust — Data Flow Diagrams (DFD)

## Level 0 Context DFD

```mermaid
flowchart LR
    Candidate["Candidate"] -->|"Offer PDF, Verification Requests, Salary Consent, Fraud Reports"| System["OFFER TRUST Platform"]
    System -->|"Risk Analysis, Duplicate Alerts, QR Offer Passport, Vault Status"| Candidate

    Company["Company Representative"] -->|"Company Profile, CIN, HR Authorizations, Case Responses"| System
    System -->|"Fraud Notifications, Verification Records"| Company

    HR["Authorized HR"] -->|"Offer Confirmation or Dispute Decisions"| System
    System -->|"Pending Verification Queue, Consented Salary Shares"| HR

    Verifier["Public QR Verifier"] -->|"Passport ID or QR Token"| System
    System -->|"Minimal Signed Confirmation Status (No Salary or PDF)"| Verifier

    Admin["Platform Administrator"] -->|"Company Approvals, Case Rulings, Appeal Reviews"| System
    System -->|"Analytics, Evidence Dossiers, Audit Logs"| Admin
```

## Level 1 Detailed Process DFD

```mermaid
flowchart TD
    Candidate["Candidate"] -->|"1. Upload PDF"| P1["Process 1.0: PDF Validation and Extraction"]
    P1 -->|"Raw PDF Bytes"| DS1[("Private Document Store")]
    P1 -->|"Normalized Text and SHA-256"| P2["Process 2.0: Duplicate and Risk Analysis"]
    DS2[("Offers and OfferDocuments DB")] <-->|"Prior Hashes and Text"| P2
    P2 -->|"Risk Signals and Separate Duplicate Alert"| Candidate

    Candidate -->|"2. Request Confirmation"| P3["Process 3.0: HR Issuer Verification"]
    HR["Authorized HR"] -->|"Confirm or Dispute"| P3
    DS3[("Companies and HRProfiles DB")] -->|"Verify HR Authority"| P3
    P3 -->|"Confirmed Offer"| P4["Process 4.0: Ed25519 Passport and QR Minting"]
    P4 -->|"Signed Receipt and QR"| DS4[("OfferPassports DB")]
    P3 -->|"Confirmed Salary"| DS5[("CompensationRecords DB")]

    Verifier["Third-Party Verifier"] -->|"Scan QR Token"| P5["Process 5.0: Public Minimal Verification"]
    DS4 -->|"Receipt and Signature Check"| P5
    P5 -->|"Non-Sensitive Status Only"| Verifier

    Candidate -->|"Grant or Revoke Consent"| P6["Process 6.0: Salary Vault RBAC"]
    DS5 --> P6
    Recipient["Authorized HR Recipient"] -->|"Request Shared Fields"| P6
    P6 -->|"Approved Field Subset + Audit"| Recipient
```
