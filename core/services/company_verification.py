"""Indian CIN structural validator and clearly labelled synthetic MCA prototype registry."""
import re

CIN_REGEX = re.compile(r"^([LU])(\d{5})([A-Z]{2})(\d{4})([A-Z]{3})(\d{6})$")

STATE_CODE_MAP = {
    "AP": "Andhra Pradesh",
    "DL": "Delhi",
    "GJ": "Gujarat",
    "HR": "Haryana",
    "KA": "Karnataka",
    "KL": "Kerala",
    "MH": "Maharashtra",
    "MP": "Madhya Pradesh",
    "OR": "Odisha",
    "PB": "Punjab",
    "RJ": "Rajasthan",
    "TN": "Tamil Nadu",
    "TS": "Telangana",
    "UP": "Uttar Pradesh",
    "WB": "West Bengal",
}

OWNERSHIP_MAP = {
    "PTC": "Private Limited Company",
    "PLC": "Public Limited Company",
    "OPC": "One Person Company",
    "NPL": "Not-for-Profit / Section 8 Company",
    "FTC": "Subsidiary of Foreign Company",
    "GAP": "General Association / Partnership",
}

# Clearly labelled synthetic prototype reference records for hackathon demonstration.
SYNTHETIC_MCA_DIRECTORY = {
    "U72200KA2019PTC123456": {
        "company_name": "VERIDIAN TECH SOLUTIONS PRIVATE LIMITED",
        "roc": "RoC-Bangalore",
        "status": "Active (Synthetic Demo Record)",
        "date_of_incorporation": "2019-04-18",
        "official_domain": "veridiantech.demo",
    },
    "U67190MH2020PLC234567": {
        "company_name": "AETHERFIN ANALYTICS LIMITED",
        "roc": "RoC-Mumbai",
        "status": "Active (Synthetic Demo Record)",
        "date_of_incorporation": "2020-08-11",
        "official_domain": "aetherfin.demo",
    },
    "U72900DL2022PTC345678": {
        "company_name": "NEXUS DIGITAL LABS PRIVATE LIMITED",
        "roc": "RoC-Delhi",
        "status": "Active (Synthetic Demo Record)",
        "date_of_incorporation": "2022-01-25",
        "official_domain": "nexusdigitallabs.demo",
    },
}


def validate_and_inspect_cin(cin_number: str) -> dict:
    """
    Validate Indian Corporate Identification Number (CIN) syntax and decode structure.

    Note: Offer Trust does NOT claim live Ministry of Corporate Affairs (MCA) API access
    without official credentials. This service performs deterministic CIN structure parsing
    and checks the clearly labelled synthetic prototype registry alongside manual MCA portal links.
    """
    cleaned = (cin_number or "").strip().upper()
    if not cleaned:
        return {
            "status": "NOT_PROVIDED",
            "valid_format": False,
            "cin": "",
            "summary": "No CIN provided. Admin can review official registration documents manually.",
            "decoded": {},
            "synthetic_registry_match": None,
            "mca_portal_url": "https://www.mca.gov.in/content/mca/global/en/mca/master-data/MDS.html",
            "honesty_note": "No external government MCA API is connected in this offline prototype.",
        }

    match = CIN_REGEX.match(cleaned)
    if not match:
        return {
            "status": "CIN_INVALID",
            "valid_format": False,
            "cin": cleaned,
            "summary": "CIN does not match the 21-character Indian MCA CIN format (e.g. U72200KA2019PTC123456).",
            "decoded": {},
            "synthetic_registry_match": None,
            "mca_portal_url": "https://www.mca.gov.in/content/mca/global/en/mca/master-data/MDS.html",
            "honesty_note": "Validated locally using official 21-character CIN structure rules.",
        }

    listing, nic_code, state_code, year, ownership_code, reg_number = match.groups()
    decoded = {
        "listing_status": "Listed" if listing == "L" else "Unlisted",
        "nic_industry_code": nic_code,
        "state_code": state_code,
        "state_name": STATE_CODE_MAP.get(state_code, f"State Code {state_code}"),
        "incorporation_year": year,
        "ownership_code": ownership_code,
        "company_class": OWNERSHIP_MAP.get(ownership_code, ownership_code),
        "roc_registration_number": reg_number,
    }

    synthetic_match = SYNTHETIC_MCA_DIRECTORY.get(cleaned)
    if synthetic_match:
        return {
            "status": "SYNTHETIC_MATCH",
            "valid_format": True,
            "cin": cleaned,
            "summary": (
                f"Valid CIN structure ({decoded['company_class']}, {decoded['state_name']}, {year}). "
                f"Matched synthetic prototype MCA record: {synthetic_match['company_name']}."
            ),
            "decoded": decoded,
            "synthetic_registry_match": synthetic_match,
            "mca_portal_url": "https://www.mca.gov.in/content/mca/global/en/mca/master-data/MDS.html",
            "honesty_note": (
                "Matched against Offer Trust synthetic hackathon MCA dataset. "
                "Verify live filings on the official MCA portal before production onboarding."
            ),
        }

    return {
        "status": "CIN_SYNTAX_VALID",
        "valid_format": True,
        "cin": cleaned,
        "summary": (
            f"Valid 21-character CIN structure ({decoded['listing_status']}, "
            f"{decoded['company_class']}, {decoded['state_name']}, Inc. {year}). "
            "Requires Admin cross-check on the official MCA Master Data portal."
        ),
        "decoded": decoded,
        "synthetic_registry_match": None,
        "mca_portal_url": "https://www.mca.gov.in/content/mca/global/en/mca/master-data/MDS.html",
        "honesty_note": (
            "CIN format verified locally; live MCA portal lookup is manual in this prototype."
        ),
    }
