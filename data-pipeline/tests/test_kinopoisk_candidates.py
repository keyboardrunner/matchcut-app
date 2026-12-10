import json
import tempfile
import unittest
from pathlib import Path

from matchcut_data.kinopoisk_candidates import export_candidates, _minimal_candidates


class KinopoiskCandidateExportTests(unittest.TestCase):
    def test_minimal_candidate_projection_excludes_provider_descriptions(self):
        rows = _minimal_candidates({"films": [{
            "filmId": 361, "nameRu": "Бойцовский клуб", "nameEn": "Fight Club",
            "year": 1999, "description": "must not be retained", "posterUrl": "https://example.test"
        }]})
        self.assertEqual(rows, [{
            "kinopoisk_id": 361, "title_ru": "Бойцовский клуб",
            "title_original": "Fight Club", "year": 1999
        }])

    def test_export_checkpoints_and_resumes_without_repeating_completed_queries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            calls = []
            def fake_fetch(keyword):
                calls.append(keyword)
                return {"films": [{
                    "filmId": 361, "nameRu": "Бойцовский клуб",
                    "nameEn": "Fight Club", "year": 1999
                }]}
            catalog = [
                {"tmdb_id": 550, "original_title": "Fight Club"},
                {"tmdb_id": 551, "original_title": "Another Film"},
            ]
            first = export_candidates(
                catalog, token="test", checkpoint_path=root / "checkpoint.json",
                ledger_path=root / "ledger.json", limit=1, per_run_limit=1,
                min_interval_seconds=0, fetcher=fake_fetch
            )
            self.assertEqual(first["processed_this_run"], 1)
            second = export_candidates(
                catalog, token="test", checkpoint_path=root / "checkpoint.json",
                ledger_path=root / "ledger.json", limit=2, per_run_limit=2,
                min_interval_seconds=0, fetcher=fake_fetch
            )
            self.assertEqual(calls, ["Fight Club", "Another Film"])
            self.assertEqual(second["completed_tmdb_count"], 2)
            checkpoint = json.loads((root / "checkpoint.json").read_text())
            self.assertEqual(len(checkpoint["candidates"]), 2)
            self.assertTrue(all("description" not in row for row in checkpoint["candidates"]))

    def test_quota_exhaustion_is_checkpointed_and_resumable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger_path = root / "ledger.json"
            ledger_path.write_text(json.dumps({
                "schema_version": 1,
                "utc_date": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).date().isoformat(),
                "providers": {"kinopoisk_candidate_search": {"attempts": 1, "last_attempt_at": None}}
            }))
            def should_not_run(keyword):
                raise AssertionError("request must be blocked by quota")
            report = export_candidates(
                [{"tmdb_id": 2, "original_title": "Next Film"}],
                token="test", checkpoint_path=root / "checkpoint.json",
                ledger_path=ledger_path, limit=1, daily_limit=1,
                per_run_limit=1, min_interval_seconds=0, fetcher=should_not_run
            )
            self.assertEqual(report["status"], "quota_deferred")
            self.assertEqual(report["completed_tmdb_count"], 0)
            self.assertEqual(report["remaining_catalog_count"], 1)
            checkpoint = json.loads((root / "checkpoint.json").read_text())
            self.assertEqual(checkpoint["completed_tmdb_ids"], [])


if __name__ == "__main__":
    unittest.main()
