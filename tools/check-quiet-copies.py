#!/usr/bin/env python3
"""Compare every project's copy of quiet-time.sh and quiet-time.cjs with the origin here.

  python3 tools/check-quiet-copies.py [folder of checkouts ...]    default: the folder this checkout sits in
  python3 tools/check-quiet-copies.py --write <checkout> ...       bring the copies in these checkouts up to date

Reads tracked files only. Exit 1 when a copy differs."""
from pathlib import Path
import subprocess
import sys

ORIGIN = Path(__file__).resolve().parent
NAMES = ("quiet-time.sh", "quiet-time.cjs")


def copies(checkout):
    listed = subprocess.run(["git", "-C", str(checkout), "ls-files", "-z", *(f":(glob)**/{n}" for n in NAMES)],
                            capture_output=True, text=True, encoding="utf-8")
    return [checkout / name for name in listed.stdout.split("\0") if name] if listed.returncode == 0 else []


def main(args):
    write = args[:1] == ["--write"]
    if write:
        checkouts = [Path(a).resolve() for a in args[1:]]
    else:
        parents = [Path(a).resolve() for a in args] or [ORIGIN.parents[1]]
        checkouts = [c for p in parents for c in sorted(p.iterdir()) if (c / ".git").exists()]
    seen = stale = 0
    for checkout in checkouts:
        for path in copies(checkout):
            origin = ORIGIN / path.name
            if path == origin or not path.is_file():
                continue
            seen += 1
            if path.read_bytes().replace(b"\r\n", b"\n") == origin.read_bytes().replace(b"\r\n", b"\n"):
                continue
            if write:
                path.write_bytes(origin.read_bytes())
                print(f"updated {path}")
            else:
                stale += 1
                print(f"differs from the origin: {path}")
    print(f"{seen} copies, {stale} stale")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
