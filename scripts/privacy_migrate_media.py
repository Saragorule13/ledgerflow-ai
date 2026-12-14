"""Encrypt existing media and register it for retention.

Run with --dry-run first. Existing files are read, written through the privacy
media store, and the plaintext original is removed only after the sealed copy
exists.
"""

import argparse
from pathlib import Path

from infer.privacy.media import write_media


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--root", default="data/media")
    args = parser.parse_args()

    root = Path(args.root)
    files = [path for path in root.rglob("*") if path.is_file() and path.suffix != ".enc"]
    print(f"{len(files)} media file(s) found")
    if not args.apply:
        for path in files[:50]:
            print("would protect", path)
        return

    for path in files:
        data = path.read_bytes()
        sealed = write_media(path, data)
        if sealed != path:
            path.unlink(missing_ok=True)
        print("protected", sealed)


if __name__ == "__main__":
    main()
