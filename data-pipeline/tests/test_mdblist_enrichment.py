import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from matchcut_data.mdblist_enrichment import run_mdblist_enrichment
from matchcut_data.multisource import ProviderPolicy, ProviderPolicyError
from matchcut_data.quota import QuotaExceededError


class MDBListEnrichmentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.catalog = self.root / "movies.jsonl"
        self.checkpoint = self.root / "checkpoint.json"
        self.ledger = self.root / "quota.json"
        self.catalog.write_text(
            '{"tmdb_id":550,"title":"Fight Club"}\n'
            '{"tmdb_id":551,"title":"The Other Film"}\n'
            '{"tmdb_id":552,"title":"No ratings"}\n',
            encoding="utf-8",
        )
        self.policy = ProviderPolicy(api_access_enabled=True, can_store_ratings=True)

    def tearDown(self):
        self.temp.cleanup()

    def test_requires_explicit_storage_policy(self):
        with self.assertRaises(ProviderPolicyError):
            run_mdblist_enrichment(
                self.catalog, self.checkpoint, self.ledger,
                policy=ProviderPolicy(api_access_enabled=True),
            )
        self.assertFalse(self.checkpoint.exists())

    def test_exact_tmdb_lookup_stores_upstream_attributed_ratings(self):
        fetcher = Mock(side_effect=[
            {"ratings": [{"source": "imdb", "value": "8.8", "votes": 200}]},
            {"ratings": [{"source": "metacritic", "value": "66", "votes": 50}]},
            {"ratings": []},
        ])
        result = run_mdblist_enrichment(
            self.catalog, self.checkpoint, self.ledger,
            policy=self.policy, limit=3, fetcher=fetcher, sleep=lambda _: None,
        )
        self.assertEqual(result["processed_this_run"], 3)
        saved = json.loads(self.checkpoint.read_text(encoding="utf-8"))
        self.assertEqual(saved["films"]["550"]["mdblist"]["ratings"][0]["provider"], "imdb")
        self.assertEqual(saved["films"]["550"]["mdblist"]["ratings"][0]["retrieved_via"], "mdblist")
        self.assertEqual(saved["films"]["552"]["mdblist"]["status"], "no_rating_observations")
        self.assertEqual(fetcher.call_args_list[0].args[0], 550)
        self.assertEqual(fetcher.call_args_list[1].args[0], 551)

    def test_resume_skips_completed_and_retries_failed_rows(self):
        fetcher = Mock(side_effect=[RuntimeError("private response body"), {"ratings": []}])
        first = run_mdblist_enrichment(
            self.catalog, self.checkpoint, self.ledger,
            policy=self.policy, limit=1, fetcher=fetcher, sleep=lambda _: None,
        )
        self.assertEqual(first["failed_provider_calls"], 1)
        second_fetcher = Mock(return_value={"ratings": [{"source": "imdb", "value": "8.1"}]})
        second = run_mdblist_enrichment(
            self.catalog, self.checkpoint, self.ledger,
            policy=self.policy, limit=2, fetcher=second_fetcher, sleep=lambda _: None,
        )
        self.assertEqual(second["processed_this_run"], 2)
        second_fetcher.assert_any_call(550, self.policy)
        second_fetcher.assert_any_call(551, self.policy)
        saved_text = self.checkpoint.read_text(encoding="utf-8")
        self.assertNotIn("private response body", saved_text)

    def test_quota_deferral_preserves_unprocessed_row_for_resume(self):
        fetcher = Mock(side_effect=QuotaExceededError("budget exhausted"))
        result = run_mdblist_enrichment(
            self.catalog, self.checkpoint, self.ledger,
            policy=self.policy, limit=3, fetcher=fetcher, sleep=lambda _: None,
        )
        self.assertEqual(result["status"], "quota_deferred")
        self.assertEqual(result["processed_this_run"], 0)
        saved = json.loads(self.checkpoint.read_text(encoding="utf-8"))
        self.assertEqual(saved["films"]["550"]["mdblist"]["status"], "quota_deferred")
        self.assertNotIn("551", saved["films"])


if __name__ == "__main__":
    unittest.main()
