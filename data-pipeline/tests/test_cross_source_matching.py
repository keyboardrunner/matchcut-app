import unittest

from matchcut_data.cross_source_matching import (
    build_candidate_crosswalk,
    build_cross_source_coverage_audit,
)


class CrossSourceMatchingTests(unittest.TestCase):
    def setUp(self):
        self.catalog = [
            {"tmdb_id": 550, "title": "Fight Club", "original_title": "Fight Club", "release_year": 1999, "imdb_id": "tt0137523"},
            {"tmdb_id": 551, "title": "Another Film", "original_title": "Another Film", "release_year": 2010},
            {"tmdb_id": 552, "title": "Another Film", "original_title": "Another Film", "release_year": 2010},
        ]

    def test_exact_imdb_match_is_candidate_not_verified(self):
        result = build_candidate_crosswalk(self.catalog, [
            {"kinopoisk_id": 361, "imdb_id": "tt0137523", "title_original": "Fight Club", "year": 1999}
        ])
        self.assertEqual(result["candidate_count"], 1)
        candidate = result["candidates"][0]
        self.assertEqual(candidate["match_method"], "imdb_id_exact")
        self.assertEqual(candidate["review_status"], "needs_manual_verification")
        self.assertIs(candidate["verified"], False)

    def test_title_and_year_match_is_manual_review_only(self):
        result = build_candidate_crosswalk(self.catalog, [
            {"kinopoisk_id": 700, "title_original": "Fight Club", "year": 1999}
        ])
        self.assertEqual(result["candidates"][0]["match_method"], "title_year_exact")
        self.assertFalse(result["candidates"][0]["verified"])

    def test_ambiguous_title_year_is_rejected(self):
        result = build_candidate_crosswalk(self.catalog, [
            {"kinopoisk_id": 701, "title_original": "Another Film", "year": 2010}
        ])
        self.assertEqual(result["candidate_count"], 0)
        self.assertEqual(result["rejected_candidate_counts"]["ambiguous_title_year"], 1)

    def test_duplicate_provider_or_tmdb_pairs_are_flagged(self):
        result = build_candidate_crosswalk(self.catalog, [
            {"kinopoisk_id": 361, "imdb_id": "tt0137523"},
            {"kinopoisk_id": 361, "imdb_id": "tt0137523"},
        ])
        self.assertTrue(all(x["review_status"] == "ambiguous_conflict" for x in result["candidates"]))

    def test_audit_excludes_conflicting_verified_pairs(self):
        audit = build_cross_source_coverage_audit(
            self.catalog,
            {"candidates": []},
            [
                {"tmdb_id": 550, "kinopoisk_id": 361, "verified": True},
                {"tmdb_id": 551, "kinopoisk_id": 361, "verified": True},
            ],
        )
        self.assertEqual(audit["verified_tmdb_mapping_count"], 0)
        self.assertEqual(audit["conflicting_verified_mapping_rows"], 2)
        self.assertEqual(audit["kinopoisk_calls_eligible"], 0)

    def test_audit_never_counts_candidate_as_verified(self):
        candidates = build_candidate_crosswalk(self.catalog, [
            {"kinopoisk_id": 361, "imdb_id": "tt0137523"}
        ])
        audit = build_cross_source_coverage_audit(
            self.catalog,
            candidates,
            [{"tmdb_id": 550, "kinopoisk_id": 361, "verified": True}],
        )
        self.assertEqual(audit["catalog_film_count"], 3)
        self.assertEqual(audit["candidate_tmdb_match_count"], 1)
        self.assertEqual(audit["verified_tmdb_mapping_count"], 1)
        self.assertEqual(audit["unmapped_catalog_count"], 2)
        self.assertEqual(audit["kinopoisk_calls_eligible"], 1)


if __name__ == "__main__":
    unittest.main()
