import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from matchcut_data.multisource import ProviderPolicy, ProviderPolicyError
from matchcut_data.multisource_enrichment import (
    load_verified_kinopoisk_mapping,
    run_resumable_enrichment,
    run_quota_aware_enrichment,
)


class ResumableEnrichmentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.catalog = self.root / "catalog.jsonl"
        self.mapping = self.root / "mapping.jsonl"
        self.output = self.root / "enrichment.json"
        self.catalog.write_text(
            '{"tmdb_id":550,"title":"Fight Club"}\n'
            '{"tmdb_id":551,"title":"Another film"}\n',
            encoding="utf-8",
        )
        self.mapping.write_text(
            '{"tmdb_id":550,"kinopoisk_id":361,"verified":true}\n'
            '{"tmdb_id":551,"kinopoisk_id":999,"verified":false}\n',
            encoding="utf-8",
        )
        self.mdblist_policy = ProviderPolicy(api_access_enabled=True, can_store_ratings=True)
        self.kp_policy = ProviderPolicy(api_access_enabled=True, can_store_metadata=True, can_store_ratings=True)

    def tearDown(self):
        self.temp.cleanup()

    def test_mapping_ignores_unverified_pairs(self):
        self.assertEqual(load_verified_kinopoisk_mapping(self.mapping), {550: 361})

    def test_job_requires_explicit_provider_and_storage_permissions(self):
        with self.assertRaises(ProviderPolicyError):
            run_resumable_enrichment(
                self.catalog, self.output, self.mapping,
                mdblist_policy=ProviderPolicy(),
                kinopoisk_policy=self.kp_policy,
            )
        self.assertFalse(self.output.exists())

    def test_job_writes_source_attributed_snapshots_and_resumes(self):
        mdblist = Mock(return_value={"ratings": [{"source": "imdb", "value": "8.8", "votes": 200}]})
        kp = Mock(return_value={
            "kinopoiskId": 361, "imdbId": "tt0137523", "nameRu": "Бойцовский клуб",
            "ratingKinopoisk": 8.7, "ratingKinopoiskVoteCount": 100,
            "ratingImdb": 8.8, "ratingImdbVoteCount": 200,
        })
        first = run_resumable_enrichment(
            self.catalog, self.output, self.mapping,
            mdblist_policy=self.mdblist_policy, kinopoisk_policy=self.kp_policy,
            limit=1, mdblist_fetcher=mdblist, kinopoisk_fetcher=kp,
        )
        self.assertEqual(first["processed_this_run"], 1)
        saved = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(saved["films"]["550"]["providers"]["mdblist"]["ratings"][0]["provider"], "imdb")
        self.assertEqual(saved["films"]["550"]["providers"]["kinopoisk"]["snapshot"]["ratings"][0]["provider"], "kinopoisk")

        second = run_resumable_enrichment(
            self.catalog, self.output, self.mapping,
            mdblist_policy=self.mdblist_policy, kinopoisk_policy=self.kp_policy,
            limit=1, mdblist_fetcher=mdblist, kinopoisk_fetcher=kp,
        )
        self.assertEqual(second["processed_this_run"], 1)
        mdblist.assert_any_call(550, self.mdblist_policy)
        mdblist.assert_any_call(551, self.mdblist_policy)
        self.assertEqual(second["checkpointed_films"], 2)

    def test_failed_provider_call_does_not_store_exception_text(self):
        def fail(*args):
            raise RuntimeError("secret token or provider payload must not leak")
        result = run_resumable_enrichment(
            self.catalog, self.output, self.mapping,
            mdblist_policy=self.mdblist_policy, kinopoisk_policy=self.kp_policy,
            limit=1, mdblist_fetcher=fail, kinopoisk_fetcher=fail,
        )
        saved_text = self.output.read_text(encoding="utf-8")
        saved = json.loads(saved_text)
        self.assertEqual(result["failed_provider_calls"], 2)
        self.assertNotIn("secret token", saved_text)
        self.assertEqual(saved["films"]["550"]["providers"]["mdblist"]["error_type"], "RuntimeError")



    def test_resume_retries_only_failed_provider(self):
        mdblist = Mock(return_value={"ratings": [{"source": "imdb", "value": "8.8", "votes": 200}]})
        kp_fail = Mock(side_effect=RuntimeError("temporary failure"))
        first = run_resumable_enrichment(
            self.catalog, self.output, self.mapping,
            mdblist_policy=self.mdblist_policy, kinopoisk_policy=self.kp_policy,
            limit=1, mdblist_fetcher=mdblist, kinopoisk_fetcher=kp_fail,
        )
        self.assertEqual(first["failed_provider_calls"], 1)

        kp_ok = Mock(return_value={
            "kinopoiskId": 361, "nameRu": "Бойцовский клуб",
            "ratingKinopoisk": 8.7, "ratingKinopoiskVoteCount": 100,
        })
        second = run_resumable_enrichment(
            self.catalog, self.output, self.mapping,
            mdblist_policy=self.mdblist_policy, kinopoisk_policy=self.kp_policy,
            limit=1, mdblist_fetcher=mdblist, kinopoisk_fetcher=kp_ok,
        )
        self.assertEqual(second["failed_provider_calls"], 0)
        mdblist.assert_called_once()
        kp_ok.assert_called_once_with(361, self.kp_policy)
        saved = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(saved["films"]["550"]["status"], "completed")


    def test_quota_aware_runner_defers_and_resumes_after_utc_day_rollover(self):
        now = [1_800_000_000.0]
        mdblist = Mock(return_value={"ratings": [{"source": "imdb", "value": "8.8", "votes": 200}]})
        kp = Mock(return_value={
            "kinopoiskId": 361, "nameRu": "Бойцовский клуб",
            "ratingKinopoisk": 8.7, "ratingKinopoiskVoteCount": 100,
        })
        ledger = self.root / "quota.json"

        first = run_quota_aware_enrichment(
            self.catalog, self.output, self.mapping, ledger,
            mdblist_policy=self.mdblist_policy, kinopoisk_policy=self.kp_policy,
            limit=2, mdblist_daily_limit=1, kinopoisk_daily_limit=1,
            per_run_limit=10, min_interval_seconds=0,
            mdblist_fetcher=mdblist, kinopoisk_fetcher=kp,
            clock=lambda: now[0], sleep=lambda seconds: None,
        )
        self.assertEqual(first["status"], "quota_deferred")
        self.assertEqual(first["quota_deferred_provider_calls"], 1)
        self.assertEqual(mdblist.call_count, 1)
        self.assertEqual(kp.call_count, 1)

        now[0] += 86_400
        second = run_quota_aware_enrichment(
            self.catalog, self.output, self.mapping, ledger,
            mdblist_policy=self.mdblist_policy, kinopoisk_policy=self.kp_policy,
            limit=2, mdblist_daily_limit=1, kinopoisk_daily_limit=1,
            per_run_limit=10, min_interval_seconds=0,
            mdblist_fetcher=mdblist, kinopoisk_fetcher=kp,
            clock=lambda: now[0], sleep=lambda seconds: None,
        )
        self.assertEqual(second["status"], "completed")
        self.assertEqual(second["quota_deferred_provider_calls"], 0)
        self.assertEqual(mdblist.call_count, 2)
        self.assertEqual(kp.call_count, 1)

if __name__ == "__main__":
    unittest.main()
