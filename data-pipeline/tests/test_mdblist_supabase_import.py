import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from matchcut_data.mdblist_supabase_import import normalize_checkpoint, run_import


class MDBListSupabaseImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "checkpoint.json"
        self.path.write_text(json.dumps({
            "schema_version": 1,
            "films": {
                "550": {"tmdb_id": 550, "mdblist": {"status": "completed", "ratings": [
                    {"provider": "imdb", "score": 8.8, "vote_count": 100, "source_url": 113,
                     "fetched_at": "2026-12-10T12:00:00+00:00"},
                    {"provider": "tomatoes", "score": 86, "vote_count": 50, "source_url": "/m/fight_club",
                     "fetched_at": "2026-12-10T12:00:00+00:00"},
                    {"provider": "letterboxd", "score": 4.2, "vote_count": 200, "source_url": "https://letterboxd.com/film/fight-club/",
                     "fetched_at": "2026-12-10T12:00:00+00:00"}
                ]}},
                "551": {"tmdb_id": 551, "mdblist": {"status": "no_rating_observations", "ratings": []}}
            }
        }), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_normalizes_provider_scale_type_and_non_url_reference(self):
        rows = normalize_checkpoint(json.loads(self.path.read_text()))
        self.assertEqual(len(rows), 3)
        self.assertEqual((rows[0]["provider"], rows[0]["rating_type"], rows[0]["scale_max"]), ("imdb", "user_rating", 10))
        self.assertIsNone(rows[0]["source_url"])
        self.assertEqual(rows[0]["source_reference"], "113")
        self.assertEqual((rows[1]["provider"], rows[1]["rating_type"], rows[1]["scale_max"]), ("rotten_tomatoes", "critic_score", 100))
        self.assertEqual(rows[1]["source_reference"], "/m/fight_club")
        self.assertEqual(rows[2]["source_url"], "https://letterboxd.com/film/fight-club/")
        self.assertIsNone(rows[2]["source_reference"])

    def test_dry_run_never_calls_rpc(self):
        with patch("matchcut_data.mdblist_supabase_import.call_supabase_rpc") as rpc:
            result = run_import(self.path, mode="dry-run")
        rpc.assert_not_called()
        self.assertEqual(result["status"], "dry_run_passed")
        self.assertEqual(result["record_count"], 3)

    def test_apply_batches_and_reports_provider_counts(self):
        with patch("matchcut_data.mdblist_supabase_import.call_supabase_rpc", return_value={"status": "completed", "processed_count": 2}) as rpc:
            result = run_import(self.path, mode="apply", batch_size=2, supabase_url="https://example.supabase.co",
                                service_key="secret", confirm_reviewed=True, confirm_production_write=True)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["batch_count"], 2)
        self.assertEqual(rpc.call_count, 2)
        self.assertEqual(result["provider_counts"]["imdb"], 1)

    def test_apply_requires_both_review_and_production_confirmation(self):
        with self.assertRaises(ValueError):
            run_import(self.path, mode="apply", supabase_url="https://example.supabase.co", service_key="secret", confirm_reviewed=True)
        with self.assertRaises(ValueError):
            run_import(self.path, mode="apply", supabase_url="https://example.supabase.co", service_key="secret")


if __name__ == "__main__":
    unittest.main()
