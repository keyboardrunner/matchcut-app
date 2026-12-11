import unittest
from unittest.mock import patch

from matchcut_data.supabase_catalog_audit import audit_catalog, fetch_table


class FakeResponse:
    def __init__(self, payload, content_range):
        self.payload = payload
        self.headers = {"Content-Range": content_range}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        import json
        return json.dumps(self.payload).encode("utf-8")


class SupabaseCatalogAuditTests(unittest.TestCase):
    def test_fetch_table_reads_pages_until_exact_count(self):
        import matchcut_data.supabase_catalog_audit as audit
        responses = [
            FakeResponse([{"id": 1}], "0-0/2"),
            FakeResponse([{"id": 2}], "1-1/2"),
        ]
        with patch.object(audit, "urlopen", side_effect=responses) as opener:
            rows = fetch_table("https://example.supabase.co", "secret", "movies", "id")
        self.assertEqual(rows, [{"id": 1}, {"id": 2}])
        self.assertEqual(opener.call_count, 2)
        first_request = opener.call_args_list[0].args[0]
        self.assertEqual(first_request.get_method(), "GET")
        self.assertIn("limit=250&offset=0", first_request.full_url)
        self.assertIsNone(first_request.get_header("Range"))

    def test_fetch_table_uses_multiple_bounded_pages_for_large_tables(self):
        import matchcut_data.supabase_catalog_audit as audit
        first_page = [{"id": i} for i in range(250)]
        second_page = [{"id": 250}]
        responses = [FakeResponse(first_page, "0-249/251"), FakeResponse(second_page, "250-250/251")]
        with patch.object(audit, "urlopen", side_effect=responses) as opener:
            rows = fetch_table("https://example.supabase.co", "secret", "movies", "id")
        self.assertEqual(len(rows), 251)
        self.assertEqual(opener.call_count, 2)
        offsets = [call.args[0].full_url for call in opener.call_args_list]
        self.assertIn("limit=250&offset=0", offsets[0])
        self.assertIn("limit=250&offset=250", offsets[1])

    def test_audit_reports_counts_and_passes_consistent_catalog(self):
        tables = {
            "movies": [{"id": "m1", "tmdb_id": 550, "title": "Fight Club"}],
            "movie_external_ids": [
                {"movie_id": "m1", "provider": "tmdb", "external_id": "550"},
                {"movie_id": "m1", "provider": "imdb", "external_id": "tt0137523"},
            ],
            "movie_ratings": [{"movie_id": "m1", "provider": "tmdb", "rating_type": "user_rating", "score": 8.4, "retrieved_via": "mdblist"}],
            "movie_import_jobs": [{"id": "j1", "provider": "tmdb", "status": "completed"}],
            "movie_dna": [],
        }
        with patch("matchcut_data.supabase_catalog_audit.fetch_table",
                   side_effect=lambda _url, _key, table, _columns: tables[table]):
            report = audit_catalog("https://example.supabase.co", "secret")
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["counts"]["movies"], 1)
        self.assertEqual(report["counts"]["external_ids"], 2)
        self.assertTrue(report["read_only"])
        self.assertEqual(report["counts"]["rating_rows_by_provider"], {"tmdb": 1})
        self.assertEqual(report["counts"]["rating_rows_by_retrieval_source"], {"mdblist": 1})

    def test_audit_flags_orphans_and_missing_tmdb_crosswalk(self):
        tables = {
            "movies": [{"id": "m1", "tmdb_id": 550, "title": "Fight Club"}],
            "movie_external_ids": [{"movie_id": "missing", "provider": "imdb", "external_id": "tt0137523"}],
            "movie_ratings": [{"movie_id": "missing", "provider": "tmdb", "rating_type": "user_rating", "score": 8.4}],
            "movie_import_jobs": [],
            "movie_dna": [],
        }
        with patch("matchcut_data.supabase_catalog_audit.fetch_table",
                   side_effect=lambda _url, _key, table, _columns: tables[table]):
            report = audit_catalog("https://example.supabase.co", "secret")
        self.assertEqual(report["status"], "issues_found")
        self.assertIn("orphan_external_id_rows", report["issues"])
        self.assertIn("orphan_rating_rows", report["issues"])
        self.assertIn("missing_or_mismatched_tmdb_external_ids", report["issues"])


if __name__ == "__main__":
    unittest.main()
