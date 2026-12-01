import base64
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from sie_sdk import SIEClient

from infer.schemas.invoice import InvoiceCandidate, LineItem


load_dotenv()

SIE_MODEL = "Qwen/Qwen3.8-27B-FP8"

EXTRACTION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "supplier_name": {"type": "string"},
        "supplier_gstin": {"type": "string"},
        "invoice_number": {"type": "string"},
        "invoice_date": {"type": "string"},
        "subtotal": {"type": "string"},
        "tax_amount": {"type": "string"},
        "total_amount": {"type": "string"},
        "currency": {"type": "string"},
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
        "tax_amount",
        "total_amount",
        "currency",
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
        .strip()
    )


def extract_invoice_with_sie(normalized_input) -> InvoiceCandidate:
    if normalized_input.source_type != "photo":
        raise ValueError(
            "SIE image extraction currently supports photos only."
        )

    api_key = os.environ.get("SIE_API_KEY")
    if not api_key:
        raise RuntimeError("SIE_API_KEY is not configured.")

    image_bytes = Path(normalized_input.storage_path).read_bytes()
    image_base64 = base64.b64encode(image_bytes).decode("ascii")

    client = SIEClient(
        api_key=api_key,
        base_url="https://api.superlinked.com",
    )

    instruction = (
        "Extract the invoice header and every line item. "
        "Return only the JSON object. "
        "Use strings for money and quantity values. "
        "Use an empty string when an HSN code is not visible."
    )

    prompt = (
        f"{instruction}\n\n"
        f"JSON schema:\n{json.dumps(EXTRACTION_SCHEMA, indent=2)}"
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

    result = client.chat_completions(
        SIE_MODEL,
        messages,
        max_completion_tokens=768,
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
    )

    choices = result.get("choices", [])
    content = choices[0]["message"].get("content") if choices else None

    if not isinstance(content, str):
        raise ValueError("SIE returned no JSON content.")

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
        tax_amount=_clean_number(fields["tax_amount"]),
        total_amount=_clean_number(fields["total_amount"]),
        currency=fields["currency"],
        line_items=line_items,
        confidence=fields["confidence"],
        source="sie",
    )