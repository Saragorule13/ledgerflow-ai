"""Stock-item mapping keys for TallyPrime inventory vouchers.

``supplier_key == ""`` is a global mapping; a supplier-specific row of the same
item overrides it. Item keys are normalised descriptions.
"""

import re


def item_key(description: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (description or "").lower()).split())


def resolve_stock_items(
    rows: list[dict],
    supplier_key: str,
) -> dict[str, dict]:
    """Merge global item mappings with the supplier's overrides."""
    resolved = {
        row["item_key"]: row
        for row in rows
        if not row.get("supplier_key")
    }
    resolved.update(
        {
            row["item_key"]: row
            for row in rows
            if row.get("supplier_key") == supplier_key and supplier_key
        }
    )
    return resolved
