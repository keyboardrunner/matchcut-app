"""Promote a reviewed, validated staging JSONL file into the local approved catalog."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from matchcut_data.catalog_validation import validate_catalog


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Promote a manually reviewed staging catalog to the local approved catalog."
    )
    parser.add_argument("--input", type=Path, required=True, help="Reviewed staging JSONL file.")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parents[3] / "data/catalog/movies.jsonl",
    )
    parser.add_argument("--confirm-reviewed", action="store_true", help="Confirm that the staging records were manually reviewed.")
    parser.add_argument("--overwrite", action="store_true", help="Allow replacing an existing approved catalog.")
    args = parser.parse_args()

    if not args.confirm_reviewed:
        print("Refusing promotion: pass --confirm-reviewed only after inspecting the staging data.", file=sys.stderr)
        return 2

    report = validate_catalog(args.input)
    if report["status"] != "passed":
        print(f"Refusing promotion: validation failed with {report['error_count']} error(s).", file=sys.stderr)
        print(json.dumps(report["errors"][:20], ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    output = args.output.resolve()
    manifest_path = output.with_name("manifest.json")
    if output.exists() and not args.overwrite:
        print(f"Refusing to overwrite existing catalog: {output}. Pass --overwrite explicitly.", file=sys.stderr)
        return 2
    if args.input.resolve() == output:
        print("Input and output paths must be different.", file=sys.stderr)
        return 2

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary_output = output.with_suffix(output.suffix + ".tmp")
    shutil.copyfile(args.input, temporary_output)
    temporary_output.replace(output)

    manifest = {
        "catalog_status": "approved_local",
        "record_count": report["record_count"],
        "source_provider": "tmdb",
        "source_file": str(args.input),
        "sha256": sha256_file(output),
        "promoted_at": datetime.now(timezone.utc).isoformat(),
        "validation": {
            "status": report["status"],
            "error_count": report["error_count"],
            "unique_tmdb_id_count": report["unique_tmdb_id_count"],
        },
        "note": "Local reviewed catalog only; this command does not publish to Supabase or deploy production data.",
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Promoted {report['record_count']} records to {output}")
    print(f"Manifest: {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
