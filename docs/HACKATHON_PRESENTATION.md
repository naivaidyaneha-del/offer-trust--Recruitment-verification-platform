# Offer Trust — Hackathon Pitch & Presentation Guide

**Product Name:** OFFER TRUST  
**Tagline:** *Verify Before You Trust.*  
**Core Message:** *"We are not building another job portal. We are building a verification layer for the recruitment ecosystem."*

---

## 60-Second Elevator Pitch

> Imagine receiving a job offer from a reputed company, celebrating your selection, and then discovering that the offer letter was fake.
>
> Thousands of candidates face recruitment impersonation, spoofed HR emails, and upfront security-deposit scams. Existing job portals help people find opportunities, but Offer Trust verifies the authenticity of the recruitment offer itself.
>
> Introducing **OFFER TRUST — Verify Before You Trust**.  
> Candidates upload an offer PDF, and our intelligent verification engine extracts key fields, flags exact or template duplicates separately, explains transparent risk indicators, and checks company identity.
>
> Our signature innovation is the **Digital Offer Passport**. Once an authorized company HR confirms the offer at the source, Offer Trust mints a cryptographically signed, QR-verifiable receipt that proves authenticity without exposing private salary data or the PDF document.
>
> Combined with our **Privacy-First Salary Vault** and **Evidence-Based Trust Registry**, Offer Trust establishes verifiable trust between candidates and employers.

---

## Slide-by-Slide Presentation Deck Outline

1. **Title Slide**: OFFER TRUST — *Verify Before You Trust.* (AI + Cybersecurity + HR Tech + Digital Trust).
2. **The Problem**: Realistic fake offer letters with real logos, fake Gmail/lookalike HR domains, and upfront laptop/security fee demands.
3. **Our Core Philosophy**: *Verify at the source. Explain every warning. Protect candidate privacy.*
4. **Architecture Overview**: 5 connected services — Document Intelligence (PyMuPDF), Duplicate & Explainable Risk Engine (SHA-256 + RapidFuzz), Company/HR Authority (CIN cross-check + RBAC), Ed25519 Digital Offer Passport, Privacy-First Salary Vault & Evidence Trust Registry.
5. **Innovation #1 — Explainable Risk + Separate Duplicate Alerts**: Why we show clear reasons and never call an unverified offer "fake" solely from a score.
6. **Innovation #2 (Secret Weapon) — Digital Offer Passport**: Why copying a QR fails — status and Ed25519 signature verify live against Offer Trust's issuer-confirmed record.
7. **Innovation #3 — Privacy-First Salary Vault**: Candidate-controlled recipient, field subset, expiry, and instant revocation aligned with DPDP principles.
8. **Innovation #4 — Evidence-Based Trust Registry**: Separating allegations from verified findings, right-of-reply for companies, and formal appeals.
9. **Business Model & Network Effect**: Free for candidates; subscriptions for employers issuing verified Offer Passports, college placement cells, and HR verification APIs.
10. **Live 3-Minute Demo**: Demo A (Suspicious Offer) → Duplicate Alert → Demo B (Legitimate Offer) → HR Confirmation → QR Passport Scan → Salary Vault & Admin Investigation.

---

## Anticipated Judge Q&A

| Judge Question | Answer |
| :--- | :--- |
| **What is your main innovation?** | The **Digital Offer Passport** combined with authorized issuer-side HR confirmation and candidate-controlled privacy. |
| **Why use AI / Document Intelligence?** | To structure messy PDF offers and explain risk indicators — never as a black-box final judge of authenticity. |
| **Can AI catch every fake letter?** | No. That is why final verification relies on authorized company HR confirmation and human investigation. |
| **Why a QR code instead of just a badge?** | A screenshot badge or copied QR cannot forge the live server status or Ed25519 signed receipt on `/verify/<token>/`. |
| **Why not blockchain?** | The employer is the authoritative source of truth. Asymmetric Ed25519 signatures and immutable audit logs deliver tamper-evident verification without unnecessary complexity or cost. |
| **How do you protect salary privacy?** | Explicit, recipient-email-locked, field-scoped, time-limited, and instantly revocable `ConsentGrant` permissions enforced server-side. |
| **How do you avoid false defamation?** | Allegations remain private during review; companies receive a right-of-reply and appeal mechanism before or after any verified warning is published. |
