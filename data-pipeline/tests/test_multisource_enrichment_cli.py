import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from matchcut_data.multisource_enrichment_cli import _write_ordered_catalog, main


class EnrichmentCliTests(unittest.TestCase):
    def test_verified_mapping_rows_are_prioritized(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog = root / "catalog.jsonl"
            mapping = root / "mapping.jsonl"
            ordered = root / "ordered.jsonl"
            catalog.write_text(
                '{"tmdb_id":10,"title":"Other"}\n'
                '{"tmdb_id":550,"title":"Fight Club"}\n',
                encoding="utf-8",
            )
            mapping.write_text(
                '{"tmdb_id":550,"kinopoisk_id":361,"verified":true}\n'
                '{"tmdb_id":10,"kinopoisk_id":999,"verified":false}\n',
                encoding="utf-8",
            )

            mapped_count = _write_ordered_catalog(catalog, ordered, mapping)
            rows = [json.loads(line) for line in ordered.read_text(encoding="utf-8").splitlines()]

            self.assertEqual(mapped_count, 1)
            self.assertEqual([row["tmdb_id"] for row in rows], [550, 10])

    def test_cli_fails_closed_without_all_rights_confirmations(self):
        with patch("sys.argv", [
            "matchcut-enrich-multisource",
            "--catalog", "catalog.jsonl",
            "--mapping", "mapping.jsonl",
            "--output", "checkpoint.json",
            "--ledger", "ledger.json",
            "--report", "report.json",
        ]):
            self.assertEqual(main(), 2)


if __name__ == "__main__":
    unittest.main()
