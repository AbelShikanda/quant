"""Verify a built public-site directory before it can be deployed.

The verifier is deliberately independent of the builder: it scans the produced
tree (filenames and text) and refuses known leaks. It is used by the build script
and can be run directly:

    python tools/verify_public_site.py dist/pages
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

FORBIDDEN_NAMES = {
    ".env",
    "account.json",
    "account_settings.json",
    "ledger.sqlite",
    "trades.sqlite",
    "goldbot.sqlite",
    "secrets.json",
}
FORBIDDEN_SUFFIXES = (
    ".sqlite",
    ".sqlite3",
    ".db",
    ".env",
    ".lnk",
    ".parquet",
    ".xlsx",
    ".xls",
    ".zip",
    ".key",
    ".pem",
    ".p12",
)
FORBIDDEN_TEXT = (
    "C:\\Users",
    "AppData",
    "PRINT SHOP",
    "ledger_path",
    "data/raw",
    "data/macro",
    "account_login",
    "QUANTMENT_PWA_TOKEN",
    "BEGIN PRIVATE KEY",
    "BEGIN RSA PRIVATE KEY",
    "sk-proj-",
    "sk-ant-",
    "token=",
    "/api/",
)
REQUIRED_FILES = (
    "index.html",
    "preview/index.html",
    "walkthrough/index.html",
    "themes/midnight/index.html",
    "themes/obsidian/index.html",
    "themes/aurora/index.html",
    "themes/ember/index.html",
    "themes/daylight/index.html",
    "404.html",
    ".nojekyll",
)


class VerifyError(RuntimeError):
    """Raised when the public site contains a forbidden item."""


def verify_tree(root: str | Path) -> list[str]:
    root = Path(root).resolve()
    if not root.is_dir():
        raise VerifyError(f"public site directory not found: {root}")
    problems: list[str] = []
    for required in REQUIRED_FILES:
        if not (root / required).is_file():
            problems.append(f"missing required file: {required}")
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        name = path.name
        if name in FORBIDDEN_NAMES or name.lower().endswith(FORBIDDEN_SUFFIXES):
            problems.append(f"forbidden file name: {path.relative_to(root)}")
            continue
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            problems.append(f"unreadable text file {path.relative_to(root)}: {exc}")
            continue
        for marker in FORBIDDEN_TEXT:
            if marker in text:
                problems.append(f"forbidden marker {marker!r} in {path.relative_to(root)}")
        if "STATIC PREVIEW" not in text.upper() and path.suffix == ".html":
            problems.append(f"missing static-preview label in {path.relative_to(root)}")
    if problems:
        raise VerifyError("; ".join(problems))
    return sorted(str(path.relative_to(root)) for path in root.rglob("*") if path.is_file())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python tools/verify_public_site.py")
    parser.add_argument("root")
    args = parser.parse_args(argv)
    try:
        files = verify_tree(args.root)
    except VerifyError as exc:
        print(f"verify_public_site failed: {exc}", file=sys.stderr)
        return 1
    print(f"verify_public_site ok: {len(files)} files, no forbidden content")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
