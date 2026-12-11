import json
import tempfile
import unittest
from pathlib import Path

from matchcut_data.kinopoisk_candidates import export_candidates, _minimal_candidates


class KinopoiskCandidateExportTests(unittest.TestCase):
    def test_search_projection_keeps_only_identity_fields(self):
        rows = _minimal_candidates({"films": [{
            "filmId": 361, "nameRu": "Бойцовский клуб", "nameEn": "Fight Club",
            "year": 1999, "description": "must not be retained", "posterUrl": "https://example.test"
        }]})
        self.assertEqual(rows, [{
            "kinopoisk_id": 361, "title_ru": "Бойцовский клуб",
            "title_original": "Fight Club", "year": 1999
        }])

    def test_search_uses_tmdb_year_and_fetches_candidate_details(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            search_calls, detail_calls = [], []
            def search(keyword):
                search_calls.append(keyword)
                return {"films": [{
                    "filmId": 361, "nameRu": "Бойцовский клуб",
                    "nameEn": "Fight Club"
                }]}
            def detail(kp_id):
                detail_calls.append(kp_id)
                return {
                    "kinopoiskId": kp_id, "imdbId": "tt0137523",
                    "nameRu": "Бойцовский клуб", "nameOriginal": "Fight Club",
                    "year": 1999, "filmLength": 139, "type": "FILM",
                    "countries": [{"country": "США"}], "genres": [{"genre": "драма"}]
                }
            report = export_candidates(
                [{"tmdb_id": 550, "title": "Fight Club", "original_title": "Fight Club",
                  "release_year": 1999}],
                token="test", checkpoint_path=root / "checkpoint.json",
                ledger_path=root / "ledger.json", limit=1, per_run_limit=2,
                min_interval_seconds=0, fetcher=search, detail_fetcher=detail,
            )
            self.assertEqual(search_calls, ["Fight Club 1999"])
            self.assertEqual(detail_calls, [361])
            self.assertEqual(report["detail_record_count"], 1)
            checkpoint = json.loads((root / "checkpoint.json").read_text())
            candidate = checkpoint["candidates"][0]
            self.assertEqual(candidate["imdb_id"], "tt0137523")
            self.assertEqual(candidate["year"], 1999)
            self.assertEqual(candidate["runtime_minutes"], 139)
            self.assertEqual(candidate["detail_status"], "fetched")
            self.assertNotIn("description", candidate)

    def test_legacy_search_checkpoint_resumes_with_detail_enrichment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "checkpoint.json").write_text(json.dumps({
                "schema_version": 1,
                "completed_tmdb_ids": [550],
                "candidates": [{
                    "kinopoisk_id": 361, "title_original": "Fight Club",
                    "source_tmdb_id_hint": 550
                }],
                "errors": []
            }))
            def unexpected_search(_):
                raise AssertionError("legacy completed search must not be repeated")
            report = export_candidates(
                [{"tmdb_id": 550, "title": "Fight Club", "original_title": "Fight Club",
                  "release_year": 1999}],
                token="test", checkpoint_path=root / "checkpoint.json",
                ledger_path=root / "ledger.json", limit=1, per_run_limit=1,
                min_interval_seconds=0, fetcher=unexpected_search,
                detail_fetcher=lambda kp_id: {
                    "kinopoiskId": kp_id, "imdbId": "tt0137523",
                    "nameOriginal": "Fight Club", "year": 1999, "type": "FILM"
                },
            )
            checkpoint = json.loads((root / "checkpoint.json").read_text())
            self.assertEqual(checkpoint["schema_version"], 2)
            self.assertEqual(report["completed_tmdb_count"], 1)
            self.assertEqual(checkpoint["candidates"][0]["detail_status"], "fetched")
            self.assertEqual(checkpoint["candidates"][0]["imdb_id"], "tt0137523")

    def test_quota_deferral_after_search_resumes_detail_without_repeating_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            search_calls, detail_calls = [], []
            def search(keyword):
                search_calls.append(keyword)
                return {"films": [{"filmId": 361, "nameEn": "Fight Club"}]}
            def detail(kp_id):
                detail_calls.append(kp_id)
                return {"kinopoiskId": kp_id, "imdbId": "tt0137523",
                        "nameOriginal": "Fight Club", "year": 1999, "type": "FILM"}
            first = export_candidates(
                [{"tmdb_id": 550, "title": "Fight Club", "original_title": "Fight Club",
                  "release_year": 1999}],
                token="test", checkpoint_path=root / "checkpoint.json",
                ledger_path=root / "ledger.json", limit=1, daily_limit=1,
                per_run_limit=1, min_interval_seconds=0,
                fetcher=search, detail_fetcher=detail,
            )
            self.assertEqual(first["status"], "quota_deferred")
            self.assertEqual(search_calls, ["Fight Club 1999"])
            self.assertEqual(detail_calls, [])
            second = export_candidates(
                [{"tmdb_id": 550, "title": "Fight Club", "original_title": "Fight Club",
                  "release_year": 1999}],
                token="test", checkpoint_path=root / "checkpoint.json",
                ledger_path=root / "ledger.json", limit=1, daily_limit=2,
                per_run_limit=2, min_interval_seconds=0,
                fetcher=search, detail_fetcher=detail,
            )
            self.assertEqual(search_calls, ["Fight Club 1999"])
            self.assertEqual(detail_calls, [361])
            self.assertEqual(second["completed_tmdb_count"], 1)

    def test_detail_response_id_must_match_requested_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report = export_candidates(
                [{"tmdb_id": 550, "title": "Fight Club", "original_title": "Fight Club",
                  "release_year": 1999}],
                token="test", checkpoint_path=root / "checkpoint.json",
                ledger_path=root / "ledger.json", limit=1, per_run_limit=2,
                min_interval_seconds=0,
                fetcher=lambda _: {"films": [{"filmId": 361, "nameEn": "Fight Club"}]},
                detail_fetcher=lambda _: {
                    "kinopoiskId": 999, "imdbId": "tt0137523",
                    "nameOriginal": "Fight Club", "year": "1999", "type": "FILM"
                },
            )
            checkpoint = json.loads((root / "checkpoint.json").read_text())
            candidate = checkpoint["candidates"][0]
            self.assertEqual(candidate["detail_status"], "error")
            self.assertEqual(candidate["detail_error_type"], "kinopoisk_id_mismatch")
            self.assertNotIn("imdb_id", candidate)
            self.assertEqual(report["error_count"], 1)

    def test_ambiguous_search_results_are_capped_and_not_auto_confirmed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def search(_):
                return {"films": [
                    {"filmId": 1, "nameEn": "The Thing"},
                    {"filmId": 2, "nameEn": "The Thing"},
                    {"filmId": 3, "nameEn": "The Thing"},
                    {"filmId": 4, "nameEn": "The Thing"},
                ]}
            def detail(kp_id):
                return {"kinopoiskId": kp_id, "nameOriginal": "The Thing", "year": 1982, "type": "FILM"}
            export_candidates(
                [{"tmdb_id": 1, "title": "The Thing", "original_title": "The Thing", "release_year": 1982}],
                token="test", checkpoint_path=root / "checkpoint.json",
                ledger_path=root / "ledger.json", limit=1, per_run_limit=4,
                min_interval_seconds=0, fetcher=search, detail_fetcher=detail,
            )
            checkpoint = json.loads((root / "checkpoint.json").read_text())
            self.assertEqual(sum(row.get("detail_status") == "fetched" for row in checkpoint["candidates"]), 3)
            self.assertEqual(sum(row.get("detail_status") == "not_fetched_candidate_limit" for row in checkpoint["candidates"]), 1)


if __name__ == "__main__":
    unittest.main()
