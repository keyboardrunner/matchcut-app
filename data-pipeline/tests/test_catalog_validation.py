import json
import tempfile
import unittest
from pathlib import Path

from matchcut_data.catalog_validation import validate_catalog


def movie(tmdb_id=1, **overrides):
    record = {
        "provider": "tmdb",
        "tmdb_id": tmdb_id,
        "title": "Example",
        "release_date": "2020-04-03",
        "release_year": 2020,
        "runtime_minutes": 100,
        "genres": [{"tmdb_id": 18, "name": "Drama"}],
        "tmdb_rating": {"score": 7.5, "vote_count": 120},
    }
    record.update(overrides)
    return record


class CatalogValidationTests(unittest.TestCase):
    def write_jsonl(self, directory: str, records: list[dict]) -> Path:
        path = Path(directory) / "movies.jsonl"
        path.write_text("".join(json.dumps(item) + "\n" for item in records), encoding="utf-8")
        return path

    def test_valid_catalog_passes_and_counts_unique_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            report = validate_catalog(self.write_jsonl(directory, [movie(1), movie(2)]))
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["record_count"], 2)
        self.assertEqual(report["unique_tmdb_id_count"], 2)

    def test_reports_year_language_genre_and_country_coverage(self):
        with tempfile.TemporaryDirectory() as directory:
            report = validate_catalog(self.write_jsonl(directory, [
                movie(1, release_year=2019, release_date="2019-01-01",
                      original_language="ko",
                      genres=[{"name": "Drama"}, {"name": "Thriller"}],
                      production_countries=[{"name": "South Korea"}]),
                movie(2, release_year=2020, release_date="2020-01-01",
                      original_language="en",
                      genres=[{"name": "Drama"}],
                      production_countries=[{"name": "United States"}]),
            ]))
        self.assertEqual(report["unique_year_count"], 2)
        self.assertEqual(report["release_year_distribution"], {"2019": 1, "2020": 1})
        self.assertEqual(report["original_language_distribution"], {"ko": 1, "en": 1})
        self.assertEqual(report["genre_distribution"], {"Drama": 2, "Thriller": 1})
        self.assertEqual(report["production_country_distribution"], {"South Korea": 1, "United States": 1})
        self.assertEqual(report["diversity_metrics"]["unique_original_language_count"], 2)
        self.assertEqual(report["diversity_metrics"]["unique_genre_count"], 2)
        self.assertEqual(report["diversity_metrics"]["unique_production_country_count"], 2)
        self.assertEqual(report["diversity_metrics"]["top_original_language_share"], 0.5)
        self.assertEqual(report["diversity_metrics"]["us_involved_production_share"], 0.5)

    def test_duplicate_ids_fail(self):
        with tempfile.TemporaryDirectory() as directory:
            report = validate_catalog(self.write_jsonl(directory, [movie(1), movie(1)]))
        self.assertEqual(report["status"], "failed")
        self.assertIn("duplicate_tmdb_id", {error["code"] for error in report["errors"]})

    def test_invalid_core_fields_fail(self):
        with tempfile.TemporaryDirectory() as directory:
            report = validate_catalog(self.write_jsonl(directory, [
                movie(0, title="", runtime_minutes=-1, tmdb_rating={"score": 12, "vote_count": -2})
            ]))
        codes = {error["code"] for error in report["errors"]}
        self.assertTrue({"invalid_tmdb_id", "missing_title", "invalid_runtime", "invalid_rating_score", "invalid_vote_count"} <= codes)

    def test_malformed_json_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "movies.jsonl"
            path.write_text('{"tmdb_id": 1}\nnot-json\n', encoding="utf-8")
            report = validate_catalog(path)
        self.assertEqual(report["status"], "failed")
        self.assertIn("invalid_json", {error["code"] for error in report["errors"]})

    def test_missing_optional_metadata_is_allowed(self):
        with tempfile.TemporaryDirectory() as directory:
            report = validate_catalog(self.write_jsonl(directory, [movie(1, runtime_minutes=None, genres=[])]))
        self.assertEqual(report["status"], "passed")


if __name__ == "__main__":
    unittest.main()
