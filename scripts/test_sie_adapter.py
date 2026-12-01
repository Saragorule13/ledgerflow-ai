import json
from pathlib import Path

from infer.adapters.file_upload import store_upload
from infer.adapters.sie_extractor import extract_invoice_with_sie


def main() -> None:
    source_file = Path("output/pdf/fake_invoice_demo.png")

    normalized_input = store_upload(
        filename=source_file.name,
        content_type="image/png",
        content=source_file.read_bytes(),
    )

    candidate = extract_invoice_with_sie(normalized_input)

    print(json.dumps(candidate.model_dump(mode="json"), indent=2))


if __name__ == "__main__":
    main()