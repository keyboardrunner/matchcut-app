import unittest
from unittest.mock import patch

from matchcut_data.multisource import (
    ProviderPolicy,
    ProviderPolicyError,
    fetch_kinopoisk_film,
    fetch_mdblist_by_tmdb_id,
    normalize_kinopoisk_snapshot,
    normalize_mdblist_ratings,
    require_snapshot_storage,
)


class ProviderPolicyTests(unittest.TestCase):
    def test_all_permissions_default_to_false(self):
        policy = ProviderPolicy()
        self.assertFalse(policy.api_access_enabled)
        self.assertFalse(policy.can_store_metadata)
        self.assertFalse(policy.can_store_ratings)
        self.assertFalse(policy.can_process_with_llm)

    def test_fetch_is_blocked_by_default(self):
        with self.assertRaises(ProviderPolicyError):
            fetch_mdblist_by_tmdb_id(550, ProviderPolicy(), api_key="test")
        with self.assertRaises(ProviderPolicyError):
            fetch_kinopoisk_film(361, ProviderPolicy(), api_token="test")

    def test_invalid_ids_are_rejected(self):
        policy = ProviderPolicy(api_access_enabled=True)
        with self.assertRaises(ValueError):
            fetch_mdblist_by_tmdb_id(0, policy, api_key="test")
        with self.assertRaises(ValueError):
            fetch_kinopoisk_film(True, policy, api_token="test")

    def test_mdblist_ratings_preserve_upstream_provider(self):
        result = normalize_mdblist_ratings({
            "ratings": [
                {"source": "imdb", "value": "8.8", "votes": 1000, "url": "https://example.test/imdb"},
                {"source": "metacritic", "value": "67", "votes": 200},
                {"value": "7.0"},
            ]
        }, fetched_at="2026-12-10T00:00:00+00:00")
        self.assertEqual([x["provider"] for x in result], ["imdb", "metacritic"])
        self.assertTrue(all(x["retrieved_via"] == "mdblist" for x in result))

    def test_kinopoisk_normalizer_keeps_rating_sources_separate_and_excludes_reviews(self):
        result = normalize_kinopoisk_snapshot({
            "kinopoiskId": 361,
            "imdbId": "tt0137523",
            "nameRu": "Бойцовский клуб",
            "ratingKinopoisk": 8.7,
            "ratingKinopoiskVoteCount": 100,
            "ratingImdb": 8.8,
            "ratingImdbVoteCount": 200,
            "ratingFilmCritics": 7.8,
            "ratingFilmCriticsVoteCount": 20,
            "reviews": [{"reviewDescription": "must not be copied"}],
        }, fetched_at="2026-12-10T00:00:00+00:00")
        self.assertEqual([x["provider"] for x in result["ratings"]], ["kinopoisk", "imdb", "film_critics"])
        self.assertNotIn("reviews", result)
        self.assertNotIn("review_text", result)

    def test_storage_is_blocked_until_field_permissions_are_explicit(self):
        snapshot = {"ratings": [{"provider": "imdb", "score": 8.8}]}
        with self.assertRaises(ProviderPolicyError):
            require_snapshot_storage(ProviderPolicy(), snapshot)
        policy = ProviderPolicy(can_store_metadata=True)
        with self.assertRaises(ProviderPolicyError):
            require_snapshot_storage(policy, snapshot)

    @patch("matchcut_data.multisource._request_json")
    def test_mdblist_client_uses_exact_tmdb_id(self, request):
        request.return_value = {"id": 550}
        result = fetch_mdblist_by_tmdb_id(550, ProviderPolicy(api_access_enabled=True), api_key="test")
        self.assertEqual(result["id"], 550)
        self.assertIn("/tmdb/movie/550/", request.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
