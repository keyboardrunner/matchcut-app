import unittest

from matchcut_data.cross_source_matching import (
    build_candidate_crosswalk,
    build_cross_source_coverage_audit,
)


class CrossSourceMatchingTests(unittest.TestCase):
    def setUp(self):
        self.catalog = [
            {"tmdb_id": 550, "title": "Fight Club", "original_title": "Fight Club",
             "release_year": 1999, "runtime_minutes": 139, "imdb_id": "tt0137523"},
            {"tmdb_id": 551, "title": "The Thing", "original_title": "The Thing",
             "release_year": 1982, "runtime_minutes": 109, "imdb_id": "tt0084787"},
            {"tmdb_id": 552, "title": "The Thing", "original_title": "The Thing",
             "release_year": 2011, "runtime_minutes": 103, "imdb_id": "tt0900000"},
        ]

    def test_unique_exact_imdb_plus_title_year_is_auto_verified(self):
        result = build_candidate_crosswalk(self.catalog, [{
            "kinopoisk_id": 361, "source_tmdb_id_hint": 550,
            "detail_status": "fetched", "imdb_id": "tt0137523",
            "title_ru": "Бойцовский клуб", "title_original": "Fight Club",
            "year": 1999, "runtime_minutes": 139, "type": "FILM",
        }])
        row = result["candidates"][0]
        self.assertFalse(row["verified"])
        self.assertTrue(row["high_confidence"])
        self.assertEqual(row["review_status"], "high_confidence_review")
        self.assertIn("exact_imdb_id", row["evidence"])
        self.assertEqual(result["high_confidence_candidate_count"], 1)

    def test_title_year_and_runtime_without_imdb_require_manual_review(self):
        result = build_candidate_crosswalk(self.catalog, [{
            "kinopoisk_id": 700, "source_tmdb_id_hint": 550,
            "detail_status": "fetched", "title_ru": "Бойцовский клуб",
            "title_original": "Fight Club", "year": 1999,
            "runtime_minutes": 139, "type": "FILM",
        }])
        row = result["candidates"][0]
        self.assertFalse(row["verified"])
        self.assertEqual(row["review_status"], "needs_manual_verification")
        self.assertEqual(row["match_method"], "exact_title_year_without_unique_imdb")

    def test_year_mismatch_blocks_auto_verification(self):
        result = build_candidate_crosswalk(self.catalog, [{
            "kinopoisk_id": 701, "source_tmdb_id_hint": 550,
            "detail_status": "fetched", "imdb_id": "tt0137523",
            "title_original": "Fight Club", "year": 2000, "type": "FILM",
        }])
        row = result["candidates"][0]
        self.assertFalse(row["verified"])
        self.assertIn("release_year_mismatch", row["conflicts"])

    def test_runtime_mismatch_blocks_auto_verification(self):
        result = build_candidate_crosswalk(self.catalog, [{
            "kinopoisk_id": 702, "source_tmdb_id_hint": 550,
            "detail_status": "fetched", "imdb_id": "tt0137523",
            "title_original": "Fight Club", "year": 1999,
            "runtime_minutes": 150, "type": "FILM",
        }])
        self.assertFalse(result["candidates"][0]["verified"])
        self.assertIn("runtime_mismatch", result["candidates"][0]["conflicts"])

    def test_search_only_candidate_never_verifies(self):
        result = build_candidate_crosswalk(self.catalog, [{
            "kinopoisk_id": 703, "source_tmdb_id_hint": 550,
            "title_original": "Fight Club",
        }])
        self.assertFalse(result["candidates"][0]["verified"])
        self.assertEqual(result["candidates"][0]["review_status"], "detail_required")

    def test_non_film_type_never_verifies(self):
        result = build_candidate_crosswalk(self.catalog, [{
            "kinopoisk_id": 704, "source_tmdb_id_hint": 550,
            "detail_status": "fetched", "imdb_id": "tt0137523",
            "title_original": "Fight Club", "year": 1999, "type": "TV_SERIES",
        }])
        self.assertFalse(result["candidates"][0]["verified"])
        self.assertIn("not_a_feature_film", result["candidates"][0]["conflicts"])

    def test_duplicate_imdb_matches_are_not_auto_verified(self):
        catalog = self.catalog + [{
            "tmdb_id": 553, "title": "Fight Club alternate",
            "original_title": "Fight Club alternate", "release_year": 1999,
            "imdb_id": "tt0137523",
        }]
        result = build_candidate_crosswalk(catalog, [{
            "kinopoisk_id": 705, "source_tmdb_id_hint": 550,
            "detail_status": "fetched", "imdb_id": "tt0137523",
            "title_original": "Fight Club", "year": 1999, "type": "FILM",
        }])
        self.assertFalse(result["candidates"][0]["verified"])

    def test_same_tmdb_claimed_by_two_kinopoisk_ids_is_conflicted(self):
        result = build_candidate_crosswalk(self.catalog, [
            {"kinopoisk_id": 706, "source_tmdb_id_hint": 550, "detail_status": "fetched",
             "imdb_id": "tt0137523", "title_original": "Fight Club", "year": 1999, "type": "FILM"},
            {"kinopoisk_id": 707, "source_tmdb_id_hint": 550, "detail_status": "fetched",
             "imdb_id": "tt0137523", "title_original": "Fight Club", "year": 1999, "type": "FILM"},
        ])
        self.assertTrue(all(not row["high_confidence"] for row in result["candidates"]))
        self.assertTrue(all(row["review_status"] == "ambiguous_one_to_one_conflict" for row in result["candidates"]))

    def test_coverage_separates_auto_verified_and_manual_mapping(self):
        crosswalk = build_candidate_crosswalk(self.catalog, [{
            "kinopoisk_id": 361, "source_tmdb_id_hint": 550,
            "detail_status": "fetched", "imdb_id": "tt0137523",
            "title_original": "Fight Club", "year": 1999, "type": "FILM",
        }])
        audit = build_cross_source_coverage_audit(
            self.catalog, crosswalk,
            [{"tmdb_id": 551, "kinopoisk_id": 777, "verified": True}],
        )
        self.assertEqual(audit["high_confidence_candidate_count"], 1)
        self.assertEqual(audit["manually_verified_mapping_count"], 1)
        self.assertEqual(audit["verified_tmdb_mapping_count"], 1)
        self.assertEqual(audit["unmapped_catalog_count"], 2)
        self.assertTrue(audit["policy"]["title_year_runtime_evidence_alone_never_auto_verifies"])
        self.assertTrue(audit["policy"]["human_approval_required_before_verified_mapping"])


if __name__ == "__main__":
    unittest.main()
