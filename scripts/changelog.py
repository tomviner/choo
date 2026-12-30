"""Keep the release history in the PyPI description in sync with CHANGELOG.md."""

import argparse
from datetime import date, datetime, timezone
from pathlib import Path


log = Path("CHANGELOG.md")
readme = Path("README.md")
marker = "\n## Release history\n"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("version", help="package version, without the v prefix")
parser.add_argument("--release", action="store_true", help="promote Unreleased notes")
parser.add_argument("--write", action="store_true", help="refresh README after edits")
args = parser.parse_args()

intro, pending, history = log.read_text(encoding="utf-8").split("\n## ", 2)
if not pending.startswith("Unreleased\n"):
    parser.error("expected ## Unreleased before the latest version")
notes = pending.removeprefix("Unreleased\n").strip()
if args.release:
    if not notes or f"\n## {args.version} — " in log.read_text(encoding="utf-8"):
        parser.error("add notes under Unreleased and choose an unused version")
    today = datetime.now(timezone.utc).date()
    history = f"{args.version} — {today}\n\n{notes}\n\n## {history}"

heading, _, body = history.partition("\n")
version, _, stamp = heading.partition(" — ")
if version != args.version or not body.split("\n## ", 1)[0].strip():
    parser.error(f"expected release notes for {args.version} at the top of the history")
date.fromisoformat(stamp)

original = readme.read_text(encoding="utf-8")
before, found, _ = original.partition(marker)
if not found:
    parser.error("missing Release history heading in README.md")
updated = before + marker + "\n### " + history.replace("\n## ", "\n### ")
if args.release:
    log.write_text(intro + "\n## Unreleased\n\n## " + history, encoding="utf-8")
if args.release or args.write:
    readme.write_text(updated, encoding="utf-8")
elif updated != original:
    parser.error("stale PyPI history; run scripts/changelog.py VERSION --write")
