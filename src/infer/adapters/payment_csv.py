import csv
import io
from decimal import Decimal, InvalidOperation

from pydantic import ValidationError

from infer.schemas.payment import PaymentRecord


class PaymentCsvValidationError(ValueError):
    """Raised when a payment CSV cannot be safely normalized."""


REQUIRED_COLUMNS = {
    "transaction_date",
    "utr",
    "payer_name",
    "amount",
    "narration",
}


def parse_payment_csv(content: bytes) -> list[PaymentRecord]:
    if not content.strip():
        raise PaymentCsvValidationError("Payment CSV is empty.")

    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise PaymentCsvValidationError(
            "Payment CSV must be UTF-8 encoded."
        ) from error

    reader = csv.DictReader(io.StringIO(decoded))
    if not reader.fieldnames:
        raise PaymentCsvValidationError("Payment CSV has no header row.")

    columns = {
        column.strip().lower()
        for column in reader.fieldnames
        if column is not None
    }
    missing_columns = REQUIRED_COLUMNS - columns
    if missing_columns:
        missing = ", ".join(sorted(missing_columns))
        raise PaymentCsvValidationError(
            f"Payment CSV is missing required columns: {missing}."
        )

    records: list[PaymentRecord] = []
    for row_number, raw_row in enumerate(reader, start=2):
        row = {
            (key.strip().lower() if key else ""): (value or "").strip()
            for key, value in raw_row.items()
        }

        if not any(row.values()):
            continue

        try:
            amount = Decimal(row["amount"].replace(",", ""))
            records.append(
                PaymentRecord(
                    transaction_date=row["transaction_date"],
                    utr=row["utr"],
                    payer_name=row["payer_name"],
                    amount=amount,
                    narration=row["narration"],
                )
            )
        except (InvalidOperation, ValidationError, ValueError, KeyError) as error:
            raise PaymentCsvValidationError(
                f"Invalid payment row {row_number}: {error}."
            ) from error

    if not records:
        raise PaymentCsvValidationError("Payment CSV contains no payment rows.")

    return records
