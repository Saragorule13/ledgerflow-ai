"""Pure mapping helpers for Zoho Books."""

from decimal import Decimal, InvalidOperation

from infer.tally.mapping import supplier_key

RATE_OPTIONS = ("0", "5", "12", "18", "28")

# GST state code (first two GSTIN digits) -> two-letter Zoho state code.
ZOHO_STATE_CODES = {
    "01": "JK",
    "02": "HP",
    "03": "PB",
    "04": "CH",
    "05": "UK",
    "06": "HR",
    "07": "DL",
    "08": "RJ",
    "09": "UP",
    "10": "BR",
    "11": "SK",
    "12": "AR",
    "13": "NL",
    "14": "MN",
    "15": "MZ",
    "16": "TR",
    "17": "ML",
    "18": "AS",
    "19": "WB",
    "20": "JH",
    "21": "OD",
    "22": "CG",
    "23": "MP",
    "24": "GJ",
    "26": "DN",
    "27": "MH",
    "29": "KA",
    "30": "GA",
    "31": "LD",
    "32": "KL",
    "33": "TN",
    "34": "PY",
    "35": "AN",
    "36": "TG",
    "37": "AP",
    "38": "LA",
    "97": "OT",
}

_STATE_CHOICES = {
    "jammu and kashmir": "JK",
    "himachal pradesh": "HP",
    "punjab": "PB",
    "chandigarh": "CH",
    "uttarakhand": "UK",
    "haryana": "HR",
    "delhi": "DL",
    "rajasthan": "RJ",
    "uttar pradesh": "UP",
    "bihar": "BR",
    "sikkim": "SK",
    "arunachal pradesh": "AR",
    "nagaland": "NL",
    "manipur": "MN",
    "mizoram": "MZ",
    "tripura": "TR",
    "meghalaya": "ML",
    "assam": "AS",
    "west bengal": "WB",
    "jharkhand": "JH",
    "odisha": "OD",
    "chhattisgarh": "CG",
    "madhya pradesh": "MP",
    "gujarat": "GJ",
    "dadra and nagar haveli and daman and diu": "DN",
    "maharashtra": "MH",
    "karnataka": "KA",
    "goa": "GA",
    "lakshadweep": "LD",
    "kerala": "KL",
    "tamil nadu": "TN",
    "puducherry": "PY",
    "andaman and nicobar islands": "AN",
    "telangana": "TG",
    "andhra pradesh": "AP",
    "ladakh": "LA",
    "other territory": "OT",
}

_VALID_CODES = set(ZOHO_STATE_CODES.values())


def rate_key(value) -> str:
    try:
        number = Decimal(str(value)).normalize()
    except (InvalidOperation, ValueError):
        return str(value).strip()
    text = format(number, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def tax_for_rate(tax_map: dict | None, rate) -> dict | None:
    key = rate_key(rate)
    entry = (tax_map or {}).get(key)
    if not entry:
        return None
    if isinstance(entry, str):
        return {"tax_id": entry, "name": None}
    tax_id = entry.get("tax_id")
    if not tax_id:
        return None
    return {"tax_id": str(tax_id), "name": entry.get("name")}


def normalise_tax_map(raw: dict | None) -> dict:
    if not isinstance(raw, dict):
        return {}
    normalised: dict[str, dict] = {}
    for rate, value in raw.items():
        key = rate_key(rate)
        if isinstance(value, str):
            if value.strip():
                normalised[key] = {"tax_id": value.strip(), "name": None}
            continue
        if isinstance(value, dict):
            tax_id = str(value.get("tax_id") or "").strip()
            if tax_id:
                normalised[key] = {
                    "tax_id": tax_id,
                    "name": value.get("name") or None,
                }
    return normalised


def zoho_place_of_supply(place_of_supply: str | None, company_gstin: str | None) -> str | None:
    raw = str(place_of_supply or "").strip()
    if raw:
        if raw.upper() in _VALID_CODES:
            return raw.upper()
        if len(raw) >= 2 and raw[:2].isdigit():
            return ZOHO_STATE_CODES.get(raw[:2])
        return _STATE_CHOICES.get(raw.casefold())
    gstin = str(company_gstin or "").strip().upper()
    if len(gstin) >= 2 and gstin[:2].isdigit():
        return ZOHO_STATE_CODES.get(gstin[:2])
    return None


def contact_is_vendor(contact: dict) -> bool:
    contact_type = str(contact.get("contact_type") or "").casefold()
    return not contact_type or "vendor" in contact_type


def matching_contacts(
    contacts: list[dict], supplier_name: str, supplier_gstin: str | None
) -> list[dict]:
    vendors = [contact for contact in contacts if contact_is_vendor(contact)]
    gstin = (supplier_gstin or "").strip().upper()
    if gstin:
        by_gstin = [
            contact
            for contact in vendors
            if str(contact.get("gst_no") or "").strip().upper() == gstin
        ]
        if by_gstin:
            return by_gstin
    key = supplier_key(supplier_name)
    return [
        contact
        for contact in vendors
        if supplier_key(str(contact.get("contact_name") or "")) == key
    ]
