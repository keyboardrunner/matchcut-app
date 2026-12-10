import json
import tempfile
import unittest
from pathlib import Path

from matchcut_data.tmdb_import import (
    allocate_year_quotas,
    build_year_sampling_plan,
    append_jsonl,
    load_seen,
    load_year_counts,
    normalize_movie,
    parse_movie_ids,
    import_movies_by_ids,
    save_seen,
)


class NormalizeMovieTests(unittest.TestCase):
    def test_normalizes_core_metadata_and_rating(self):
        discover = {
            "id": 42,
            "title": "Example",
            "original_title": "Example Original",
            "release_date": "2020-04-03",
            "original_language": "en",
            "vote_average": 7.5,
            "vote_count": 123,
        }
        details = {
            **discover,
            "runtime": 101,
            "imdb_id": "tt0000042",
            "production_countries": [{"iso_3166_1": "US", "name": "United States"}],
            "genres": [{"id": 18, "name": "Drama"}],
            "credits": {
                "crew": [{"id": 7, "name": "Director Name", "job": "Director"}],
                "cast": [{"id": 8, "name": "Actor Name", "character": "Role", "order": 0}],
            },
            "keywords": {"keywords": [{"id": 9, "name": "identity"}]},
        }
        result = normalize_movie(discover, details)
        self.assertEqual(result["tmdb_id"], 42)
        self.assertEqual(result["release_year"], 2020)
        self.assertEqual(result["runtime_minutes"], 101)
        self.assertEqual(result["tmdb_rating"]["score"], 7.5)
        self.assertEqual(result["tmdb_rating"]["vote_count"], 123)
        self.assertEqual(result["directors"][0]["tmdb_person_id"], 7)
        self.assertEqual(result["keywords"][0]["name"], "identity")

    def test_missing_optional_fields_remain_null_or_empty(self):
        result = normalize_movie({"id": 1, "title": "Untitled"}, {"id": 1, "title": "Untitled"})
        self.assertIsNone(result["release_year"])
        self.assertIsNone(result["runtime_minutes"])
        self.assertEqual(result["genres"], [])
        self.assertEqual(result["cast"], [])


    def test_append_jsonl_writes_one_valid_json_object_per_line(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "movies.jsonl"
            append_jsonl(path, {"tmdb_id": 1, "title": "First"})
            append_jsonl(path, {"tmdb_id": 2, "title": "Second"})
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)
            self.assertEqual([json.loads(line)["tmdb_id"] for line in lines], [1, 2])

    def test_seen_checkpoint_uses_real_newlines(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "seen.txt"
            save_seen(path, {3, 1, 2})
            self.assertEqual(path.read_text(encoding="utf-8").splitlines(), ["1", "2", "3"])
            self.assertEqual(load_seen(path), {1, 2, 3})


class ExactIdImportTests(unittest.TestCase):
    def test_parse_movie_ids_deduplicates_and_preserves_order(self):
        self.assertEqual(parse_movie_ids("335984,8363,335984,244786"), [335984, 8363, 244786])
        self.assertIsNone(parse_movie_ids(None))
        self.assertIsNone(parse_movie_ids("  "))

    def test_parse_movie_ids_rejects_invalid_values(self):
        from argparse import ArgumentTypeError
        with self.assertRaises(ArgumentTypeError):
            parse_movie_ids("335984,not-an-id")
        with self.assertRaises(ArgumentTypeError):
            parse_movie_ids("0")

    def test_exact_id_import_fetches_details_and_skips_seen_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            raw, normalized, state = root / "raw.jsonl", root / "movies.jsonl", root / "seen.txt"
            save_seen(state, {335984})
            calls = []
            def fake_fetcher(path, params, token):
                calls.append((path, params, token))
                movie_id = int(path.rsplit("/", 1)[1])
                return {"id": movie_id, "title": "Whiplash", "original_title": "Whiplash",
                        "release_date": "2014-10-10", "runtime": 107, "imdb_id": "tt2582802",
                        "genres": [{"id": 18, "name": "Drama"}],
                        "keywords": {"keywords": [{"id": 1, "name": "music"}]}}
            result = import_movies_by_ids([335984, 244786], token="test-token",
                raw_details_path=raw, normalized_path=normalized, state_path=state, fetcher=fake_fetcher)
            self.assertEqual(result, {"imported": 1, "skipped": 1, "total_seen": 2})
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][0], "/movie/244786")
            self.assertEqual(calls[0][1]["append_to_response"], "credits,keywords")
            rows = [json.loads(line) for line in normalized.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(rows[0]["tmdb_id"], 244786)
            self.assertEqual(rows[0]["imdb_id"], "tt2582802")

    def test_exact_id_import_rejects_unexpected_returned_id(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def fake_fetcher(path, params, token): return {"id": 999, "title": "Wrong film"}
            from matchcut_data.tmdb_import import TMDBError
            with self.assertRaises(TMDBError):
                import_movies_by_ids([244786], token="test-token", raw_details_path=root / "raw.jsonl",
                    normalized_path=root / "movies.jsonl", state_path=root / "seen.txt", fetcher=fake_fetcher)


class StratifiedSamplingTests(unittest.TestCase):
    def test_year_quotas_cover_every_year_evenly(self):
        quotas = allocate_year_quotas(100, 2010, 2024)
        self.assertEqual(sum(quotas.values()), 100)
        self.assertEqual(set(quotas), set(range(2010, 2025)))
        self.assertLessEqual(max(quotas.values()) - min(quotas.values()), 1)
        self.assertEqual(quotas[2010], 7)
        self.assertEqual(quotas[2024], 6)

    def test_year_quotas_handle_small_samples(self):
        self.assertEqual(allocate_year_quotas(3, 2020, 2024), {
            2020: 1, 2021: 1, 2022: 1, 2023: 0, 2024: 0,
        })

    def test_invalid_year_range_is_rejected(self):
        with self.assertRaises(ValueError):
            allocate_year_quotas(100, 2024, 2010)

    def test_diversity_sampling_plan_uses_all_dimensions_for_small_year_quota(self):
        plan = build_year_sampling_plan(2010, 6, 0)
        self.assertEqual(sum(quota for _, _, quota in plan), 6)
        self.assertEqual({name for name, _, _ in plan}, {
            "popularity", "vote_count", "language", "genre", "country",
        })
        filters = [params for _, params, _ in plan]
        self.assertTrue(any("with_original_language" in item for item in filters))
        self.assertTrue(any("with_genres" in item for item in filters))
        self.assertTrue(any("with_origin_country" in item for item in filters))

    def test_large_year_quota_spreads_each_dimension_across_multiple_targets(self):
        plan = build_year_sampling_plan(2020, 333, 10)
        self.assertEqual(sum(quota for _, _, quota in plan), 333)
        for dimension, filter_name, expected_min in (
            ("language", "with_original_language", 2),
            ("genre", "with_genres", 3),
            ("country", "with_origin_country", 3),
        ):
            dimension_lanes = [(params, amount) for name, params, amount in plan if name == dimension]
            self.assertGreaterEqual(len(dimension_lanes), expected_min)
            self.assertTrue(all(filter_name in params and amount > 0 for params, amount in dimension_lanes))

    def test_rotating_targets_cover_more_than_one_target_over_years(self):
        plans = [build_year_sampling_plan(2010 + index, 333, index) for index in range(15)]
        genres = {
            params["with_genres"]
            for plan in plans for name, params, _ in plan
            if name == "genre"
        }
        languages = {
            params["with_original_language"]
            for plan in plans for name, params, _ in plan
            if name == "language"
        }
        self.assertGreaterEqual(len(genres), 18)
        self.assertGreaterEqual(len(languages), 19)

    def test_diversity_sampling_plan_never_exceeds_small_year_quota(self):
        for quota in range(1, 8):
            plan = build_year_sampling_plan(2020, quota, 2)
            self.assertEqual(sum(amount for _, _, amount in plan), quota)

    def test_load_year_counts_supports_resume(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "movies.jsonl"
            path.write_text(
                json.dumps({"tmdb_id": 1, "release_year": 2010}) + "\n"
                + json.dumps({"tmdb_id": 2, "release_year": 2010}) + "\n"
                + json.dumps({"tmdb_id": 3, "release_year": 2011}) + "\n",
                encoding="utf-8",
            )
            self.assertEqual(load_year_counts(path), {2010: 2, 2011: 1})


if __name__ == "__main__":
    unittest.main()
