"""B7: package a dataset for publication, or fetch and verify one by URI.

    python -m scripts.publish package runs/b1/is-dataset-v1 out.tar.gz --storage https://...
    python -m scripts.publish verify https://.../out.tar.gz --root 0x...
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from data.cas import IntegrityError
from data.publish import describe, fetch_and_verify, package


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    pack = sub.add_parser("package")
    pack.add_argument("directory", type=Path)
    pack.add_argument("archive", type=Path)
    pack.add_argument("--storage", required=True, help="public URI the archive will live at")
    check = sub.add_parser("verify")
    check.add_argument("uri")
    check.add_argument("--root", help="dataset_root the archive must reproduce")
    args = parser.parse_args()

    if args.command == "package":
        manifest = package(args.directory, args.archive, storage=args.storage)
        print(f'{{"archive": "{args.archive}", "dataset_root": "{manifest.dataset_root}"}}')
        return 0
    try:
        print(describe(fetch_and_verify(args.uri, args.root)))
    except (IntegrityError, ValueError) as exc:
        print(f"verification failed: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        # Network faults (dropped TLS records, timeouts) are not integrity failures.
        print(f"download failed, nothing was verified; retry: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
