"""Duplicate and template similarity detection (kept intentionally separate from fraud score)."""
from rapidfuzz import fuzz

from verification.models import Offer, OfferDocument

SIMILARITY_FLAG_THRESHOLD = 78.0


def analyze_duplicates(offer: Offer, sha256_hash: str, normalized_text: str) -> dict:
    """
    Detect exact SHA-256 duplicates, RapidFuzz template similarities, and matching offer details.

    Important design rule: Duplicate detection raises its own alert for review and does NOT
    automatically increase the rule-based fraud score or label a document fraudulent.
    """
    matches = []
    exact_count = 0
    similar_count = 0
    metadata_count = 0

    # A. Exact SHA-256 file duplicate detection
    exact_docs = (
        OfferDocument.objects.select_related("offer")
        .filter(sha256_hash=sha256_hash)
        .exclude(offer=offer)
    )
    seen_offer_ids = set()
    for doc in exact_docs:
        exact_count += 1
        seen_offer_ids.add(doc.offer_id)
        matches.append(
            {
                "match_type": "EXACT_SHA256",
                "similarity_percent": 100.0,
                "matched_offer_id": doc.offer_id,
                "matched_company": doc.offer.extracted_company_name or "Unspecified",
                "matched_reference": doc.offer.offer_reference_number or "N/A",
                "uploaded_at": doc.created_at.strftime("%Y-%m-%d %H:%M UTC"),
                "same_candidate": doc.offer.candidate_id == offer.candidate_id,
                "explanation": "Exact byte-for-byte SHA-256 fingerprint match with a previously uploaded PDF.",
            }
        )

    # B. Similar document detection using RapidFuzz
    if normalized_text and len(normalized_text) >= 40:
        other_docs = (
            OfferDocument.objects.select_related("offer")
            .exclude(offer=offer)
            .exclude(offer_id__in=seen_offer_ids)
        )
        for doc in other_docs:
            if not doc.normalized_text or len(doc.normalized_text) < 40:
                continue
            score = round(float(fuzz.token_set_ratio(normalized_text, doc.normalized_text)), 1)
            if score >= SIMILARITY_FLAG_THRESHOLD:
                similar_count += 1
                seen_offer_ids.add(doc.offer_id)
                matches.append(
                    {
                        "match_type": "SIMILAR_TEMPLATE",
                        "similarity_percent": score,
                        "matched_offer_id": doc.offer_id,
                        "matched_company": doc.offer.extracted_company_name or "Unspecified",
                        "matched_reference": doc.offer.offer_reference_number or "N/A",
                        "uploaded_at": doc.created_at.strftime("%Y-%m-%d %H:%M UTC"),
                        "same_candidate": doc.offer.candidate_id == offer.candidate_id,
                        "explanation": (
                            f"RapidFuzz text similarity is {score}% (>= {SIMILARITY_FLAG_THRESHOLD}% threshold). "
                            "Flagged for review; legitimate templates can resemble each other."
                        ),
                    }
                )

    # C. Matching company and offer reference / role details
    if offer.offer_reference_number:
        ref_matches = (
            Offer.objects.filter(offer_reference_number__iexact=offer.offer_reference_number)
            .exclude(id=offer.id)
            .exclude(id__in=seen_offer_ids)
        )
        for other in ref_matches:
            metadata_count += 1
            matches.append(
                {
                    "match_type": "MATCHING_OFFER_DETAILS",
                    "similarity_percent": None,
                    "matched_offer_id": other.id,
                    "matched_company": other.extracted_company_name or "Unspecified",
                    "matched_reference": other.offer_reference_number,
                    "uploaded_at": other.created_at.strftime("%Y-%m-%d %H:%M UTC"),
                    "same_candidate": other.candidate_id == offer.candidate_id,
                    "explanation": (
                        f"Shares Offer Reference Number '{other.offer_reference_number}' with Offer #{other.id}."
                    ),
                }
            )

    if exact_count > 0:
        status = Offer.DuplicateStatus.EXACT_DUPLICATE
    elif similar_count > 0:
        status = Offer.DuplicateStatus.SIMILAR_DOCUMENT
    elif metadata_count > 0:
        status = Offer.DuplicateStatus.METADATA_MATCH
    else:
        status = Offer.DuplicateStatus.NONE

    return {
        "duplicate_status": status,
        "exact_count": exact_count,
        "similar_count": similar_count,
        "metadata_match_count": metadata_count,
        "total_alerts": len(matches),
        "matches": matches,
        "disclaimer": (
            "Duplicate and similarity alerts are tracked separately from the risk score. "
            "A similar or duplicate document is flagged for review and is NOT automatically labelled fraudulent."
        ),
    }
