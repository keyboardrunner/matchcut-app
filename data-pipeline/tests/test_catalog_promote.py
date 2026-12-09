import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from matchcut_data.catalog_promote import main


VALID_MOVIE = {
    "provider": "tmdb",
    "tmdb_id": 42,
    "title": "Example",
    "release_date": "2020-04-03",
    "release_year": 2020,
    "runtime_minutes": 101,
    "genres": [],
    "tmdb_rating": {"score": 7.5, "vote_count": 123},
}


class CatalogPromotionTests(unittest.TestCase):
    def test_requires_explicit_review_confirmation(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "staging.jsonl"
            source.write_text(json.dumps(VALID_MOVIE) + "\n", encoding="utf-8")
            with patch("sys.argv", ["promote", "--input", str(source), "--output", str(Path(directory) / "catalog.jsonl")]):
                self.assertEqual(main(), 2)

    def test_promotes_valid_reviewed_catalog_and_writes_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "staging.jsonl"
            output = Path(directory) / "catalog" / "movies.jsonl"
            source.write_text(json.dumps(VALID_MOVIE) + "\n", encoding="utf-8")
            with patch("sys.argv", ["promote", "--input", str(source), "--output", str(output), "--confirm-reviewed"]):
                self.assertEqual(main(), 0)
            self.assertEqual(output.read_text(encoding="utf-8"), source.read_text(encoding="utf-8"))
            manifest = json.loads((output.parent / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["record_count"], 1)
            self.assertEqual(manifest["catalog_status"], "approved_local")


if __name__ == "__main__":
    unittest.main()
