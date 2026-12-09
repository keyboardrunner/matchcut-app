import json
import tempfile
import unittest
from pathlib import Path

from matchcut_data.tmdb_import import append_jsonl, load_seen, normalize_movie, save_seen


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


if __name__ == "__main__":
    unittest.main()
