"""Apply privacy retention windows.

Run with --dry-run first. Media/message bodies expire; audit history is only
reported because deleting it changes what the hash chain can verify.
"""

import argparse
import json

from infer.privacy.retention import run_maintenance


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="delete/redact expired data")
    args = parser.parse_args()
    print(json.dumps(run_maintenance(dry_run=not args.apply), indent=2))


if __name__ == "__main__":
    main()
