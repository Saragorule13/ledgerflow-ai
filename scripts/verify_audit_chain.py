"""Verify the HMAC audit chain offline."""

import json

from infer.database import verify_audit_chain


def main() -> None:
    print(json.dumps(verify_audit_chain(), indent=2))


if __name__ == "__main__":
    main()
