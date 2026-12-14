import base64
import json

from infer.adapters.sie_client import CORE_PROVISION_TIMEOUT_S, call_sie, model
from infer.privacy.media import read_media
from infer.schemas.invoice import InvoiceCandidate, LineItem

SIE_MODEL = model("extraction")

# Keeps prompt + image + output inside the model's 8,192-token context.
MAX_DOCUMENT_TEXT_CHARS = 8000

EXTRACTION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "supplier_name": {"type": "string"},
        "supplier_gstin": {"type": "string"},
        "invoice_number": {"type": "string"},
        "invoice_date": {"type": "string"},
        "subtotal": {"type": "string"},
        "discount_amount": {"type": "string"},
        "freight_amount": {"type": "string"},
        "other_charges_amount": {"type": "string"},
        "cess_amount": {"type": "string"},
        "tax_amount": {"type": "string"},
        "total_amount": {"type": "string"},
        "currency": {"type": "string"},
        "place_of_supply": {"type": "string"},
        "reverse_charge": {"type": "boolean"},
        "confidence": {
            "type": "number",
            "minimum": 0,
            "maximum": 1,
        },
        "line_items": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "description": {"type": "string"},
                    "quantity": {"type": "string"},
                    "unit_price": {"type": "string"},
                    "tax_rate": {"type": "string"},
                    "hsn_code": {"type": "string"},
                    "confidence": {
                        "type": "number",
                        "minimum": 0,
                        "maximum": 1,
                    },
                },
                "required": [
                    "description",
                    "quantity",
                    "unit_price",
                    "tax_rate",
                    "hsn_code",
                    "confidence",
                ],
            },
        },
    },
    "required": [
        "supplier_name",
        "supplier_gstin",
        "invoice_number",
        "invoice_date",
        "subtotal",
        "discount_amount",
        "freight_amount",
        "other_charges_amount",
        "cess_amount",
        "tax_amount",
        "total_amount",
        "currency",
        "place_of_supply",
        "reverse_charge",
        "confidence",
        "line_items",
    ],
}


def _clean_number(value: str) -> str:
    return (
        value
        .replace(",", "")
        .replace("%", "")
        .replace("₹", "")
        .replace("INR", "")
        .replace("Rs.", "")
        .strip()
    )


def extract_invoice_with_sie(
    normalized_input,
    document_text: str | None = None,
    page_count: int = 1,
) -> InvoiceCandidate:
    """Extract an invoice from an image.

    ``document_text`` is OCR text for every page. For multi-page PDFs it is
    added to the prompt so line items beyond the first page are not lost.
    """
    if normalized_input.source_type != "photo":
        raise ValueError(
            "SIE image extraction currently supports photos only."
        )

    image_bytes = read_media(normalized_input.storage_path)
    image_base64 = base64.b64encode(image_bytes).decode("ascii")

    instruction = (
        "Extract the invoice header and every line item. "
        "Return only the JSON object. "
        "Use strings for money and quantity values. "
        "Use an empty string when an HSN code is not visible. "
        "discount_amount, freight_amount, other_charges_amount and cess_amount "
        "are separate from subtotal; use 0 when the invoice does not show them. "
        "tax_amount is GST only; put CESS in cess_amount. "
        "reverse_charge is true only when the invoice says RCM or reverse charge. "
        "place_of_supply is the state name or two-digit code when shown. "
        "Write invoice_date as YYYY-MM-DD."
    )

    prompt = (
        f"{instruction}\n\n"
        f"JSON schema:\n{json.dumps(EXTRACTION_SCHEMA)}"
    )
    multi_page = page_count > 1 and bool(document_text)
    if multi_page:
        prompt += (
            f"\n\nThe image shows page 1 of {page_count}. Text recognised from all "
            "pages follows; include line items from every page.\n"
            f"{document_text[:MAX_DOCUMENT_TEXT_CHARS]}"
        )

    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {
                    "type": "image_url",
                    "image_url": {
                        "url": (
                            f"data:{normalized_input.mime_type};"
                            f"base64,{image_base64}"
                        )
                    },
                },
            ],
        }
    ]

    result = call_sie(
        "invoice extraction",
        lambda sie: sie.chat_completions(
            SIE_MODEL,
            messages,
            max_completion_tokens=2048 if multi_page else 1024,
            extra_body={
                "temperature": 0,
                "presence_penalty": 0,
            },
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "invoice_with_line_items",
                    "strict": True,
                    "schema": EXTRACTION_SCHEMA,
                },
            },
            provision_timeout_s=CORE_PROVISION_TIMEOUT_S,
        ),
    )

    choices = result.get("choices", [])
    content = choices[0]["message"].get("content") if choices else None

    if not isinstance(content, str):
        raise TypeError("SIE returned no JSON content.")

    fields = json.loads(content)

    line_items = [
        LineItem(
            description=item["description"],
            quantity=_clean_number(item["quantity"]),
            unit_price=_clean_number(item["unit_price"]),
            tax_rate=_clean_number(item["tax_rate"]),
            hsn_code=item["hsn_code"] or None,
            confidence=item["confidence"],
        )
        for item in fields["line_items"]
    ]

    return InvoiceCandidate(
        supplier_name=fields["supplier_name"],
        supplier_gstin=fields["supplier_gstin"],
        invoice_number=fields["invoice_number"],
        invoice_date=fields["invoice_date"],
        subtotal=_clean_number(fields["subtotal"]),
        discount_amount=_clean_number(fields.get("discount_amount") or "0") or "0",
        freight_amount=_clean_number(fields.get("freight_amount") or "0") or "0",
        other_charges_amount=_clean_number(fields.get("other_charges_amount") or "0") or "0",
        cess_amount=_clean_number(fields.get("cess_amount") or "0") or "0",
        tax_amount=_clean_number(fields["tax_amount"]),
        total_amount=_clean_number(fields["total_amount"]),
        place_of_supply=fields.get("place_of_supply") or None,
        reverse_charge=bool(fields.get("reverse_charge")),
        currency=fields["currency"],
        line_items=line_items,
        confidence=fields["confidence"],
        source="sie",
    )
