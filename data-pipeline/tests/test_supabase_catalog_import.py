import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from matchcut_data.supabase_catalog_import import run_import


def write_catalog(directory: str, count: int = 2) -> Path:
    path = Path(directory) / "movies.jsonl"
    records = []
    for movie_id in range(1, count + 1):
        records.append({
            "provider": "tmdb",
            "tmdb_id": movie_id,
            "imdb_id": f"tt000000{movie_id}",
            "title": f"Movie {movie_id}",
            "original_title": f"Original {movie_id}",
            "release_date": "2020-04-03",
            "release_year": 2020,
            "runtime_minutes": 100,
            "original_language": "en",
            "production_countries": [{"iso_3166_1": "US", "name": "United States"}],
            "genres": [{"tmdb_id": 18, "name": "Drama"}],
            "synopsis": "A test synopsis",
            "keywords": [{"tmdb_id": 1, "name": "test"}],
            "directors": [{"tmdb_person_id": 2, "name": "Director"}],
            "cast": [{"tmdb_person_id": 3, "name": "Actor", "character": "Role", "order": 0}],
            "tmdb_rating": {
                "score": 7.5, "scale_min": 0, "scale_max": 10,
                "vote_count": 123, "fetched_at": "2026-12-10T12:00:00+00:00"
            },
            "popularity": 22.4,
            "poster_path": "/poster.jpg",
            "backdrop_path": "/backdrop.jpg",
            "source_url": f"https://www.themoviedb.org/movie/{movie_id}",
            "fetched_at": "2026-12-10T12:00:00+00:00",
        })
    path.write_text("".join(json.dumps(item) + "\n" for item in records), encoding="utf-8")
    return path


class SupabaseCatalogImportTests(unittest.TestCase):
    def test_dry_run_validates_and_never_calls_network(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_catalog(directory, 3)
            result = run_import(path, mode="dry-run", batch_size=2)
        self.assertEqual(result["status"], "dry_run_passed")
        self.assertEqual(result["record_count"], 3)
        self.assertEqual(result["batch_count"], 2)
        self.assertTrue(result["no_network_calls"])
        self.assertTrue(result["no_database_writes"])

    def test_apply_requires_manual_review_confirmation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_catalog(directory, 1)
            with self.assertRaisesRegex(ValueError, "confirm-reviewed"):
                run_import(path, mode="apply", supabase_url="https://example.supabase.co", service_key="secret")

    def test_apply_uses_bounded_batches_and_reports_rpc_results(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_catalog(directory, 3)
            with patch(
                "matchcut_data.supabase_catalog_import.call_supabase_rpc",
                side_effect=[
                    {"status": "completed", "processed_count": 2, "inserted_count": 2},
                    {"status": "completed", "processed_count": 1, "inserted_count": 1},
                ],
            ) as rpc:
                result = run_import(
                    path, mode="apply", batch_size=2,
                    supabase_url="https://example.supabase.co",
                    service_key="test-service-role",
                    confirm_reviewed=True,
                )
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["batch_count"], 2)
        self.assertEqual(rpc.call_count, 2)

    def test_partial_failure_keeps_successful_batch_ledger_in_report(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_catalog(directory, 3)
            with patch(
                "matchcut_data.supabase_catalog_import.call_supabase_rpc",
                side_effect=[
                    {"status": "completed", "processed_count": 2},
                    RuntimeError("network unavailable"),
                ],
            ):
                result = run_import(
                    path, mode="apply", batch_size=2,
                    supabase_url="https://example.supabase.co",
                    service_key="test-service-role",
                    confirm_reviewed=True,
                )
        self.assertEqual(result["status"], "partial_failure")
        self.assertEqual(result["batch_count"], 1)
        self.assertEqual(result["failed_batch"], 2)

    def test_rejects_non_array_import_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_catalog(directory, 1)
            record = json.loads(path.read_text(encoding="utf-8"))
            record["keywords"] = "not-an-array"
            path.write_text(json.dumps(record) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Catalog validation failed"):
                run_import(path, mode="dry-run")

    def test_batch_size_is_bounded_by_database_transaction_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_catalog(directory, 1)
            with self.assertRaisesRegex(ValueError, "between 1 and 250"):
                run_import(path, mode="dry-run", batch_size=251)


if __name__ == "__main__":
    unittest.main()
