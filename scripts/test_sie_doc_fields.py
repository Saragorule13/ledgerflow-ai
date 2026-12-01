import base64
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from sie_sdk import SIEClient


load_dotenv()

api_key = os.environ["SIE_API_KEY"]

client = SIEClient(
    api_key=api_key,
    base_url="https://api.superlinked.com",
)

schema = {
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
    ],
}

instruction = (
    "Extract the invoice fields described by the JSON schema. "
    "Return only the JSON object."
)

prompt = (
    f"{instruction}\n\n"
    f"JSON schema:\n{json.dumps(schema, indent=2)}"
)

image = base64.b64encode(
    Path("output/pdf/fake_invoice_demo.png").read_bytes()
).decode("ascii")

messages = [
    {
        "role": "user",
        "content": [
            {"type": "text", "text": prompt},
            {
                "type": "image_url",
                "image_url": {
                    "url": f"data:image/png;base64,{image}"
                },
            },
        ],
    }
]

result = client.chat_completions(
    "Qwen/Qwen3.8-27B-FP8",
    messages,
    max_completion_tokens=512,
    extra_body={
        "temperature": 0,
        "presence_penalty": 0,
    },
    response_format={
        "type": "json_schema",
        "json_schema": {
            "name": "invoice_fields",
            "strict": True,
            "schema": schema,
        },
    },
)

choices = result["choices"]
content = choices[0]["message"]["content"] if choices else None

if not isinstance(content, str):
    raise ValueError("SIE returned no JSON content.")

print(json.dumps(json.loads(content), indent=2))