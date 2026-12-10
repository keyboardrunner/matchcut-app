import json
import tempfile
import unittest
from pathlib import Path

from matchcut_data.quota import QuotaAwareFetcher, QuotaExceededError


class QuotaAwareFetcherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.ledger = Path(self.temp.name) / "quota.json"
        self.now = [1_800_000_000.0]
        self.sleeps = []

    def tearDown(self):
        self.temp.cleanup()

    def clock(self):
        return self.now[0]

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now[0] += seconds

    def test_persists_daily_budget_across_instances(self):
        calls = []
        first = QuotaAwareFetcher(
            lambda *args: calls.append(args) or {"ok": True},
            provider="mdblist", ledger_path=self.ledger, daily_limit=2,
            per_run_limit=5, min_interval_seconds=0, clock=self.clock, sleep=self.sleep,
        )
        first(1, "policy")
        second = QuotaAwareFetcher(
            lambda *args: calls.append(args) or {"ok": True},
            provider="mdblist", ledger_path=self.ledger, daily_limit=2,
            per_run_limit=5, min_interval_seconds=0, clock=self.clock, sleep=self.sleep,
        )
        second(2, "policy")
        with self.assertRaises(QuotaExceededError):
            second(3, "policy")
        saved = json.loads(self.ledger.read_text())
        self.assertEqual(saved["providers"]["mdblist"]["attempts"], 2)

    def test_retries_only_transient_errors_and_charges_each_attempt(self):
        class TemporaryError(Exception):
            status_code = 429
            retry_after_seconds = 3

        calls = [0]
        def fetch(*args):
            calls[0] += 1
            if calls[0] == 1:
                raise TemporaryError()
            return {"ok": True}

        wrapped = QuotaAwareFetcher(
            fetch, provider="kinopoisk", ledger_path=self.ledger,
            daily_limit=10, per_run_limit=10, min_interval_seconds=0,
            max_retries=2, clock=self.clock, sleep=self.sleep,
        )
        self.assertEqual(wrapped(361, "policy"), {"ok": True})
        self.assertEqual(calls[0], 2)
        self.assertIn(3, self.sleeps)
        saved = json.loads(self.ledger.read_text())
        self.assertEqual(saved["providers"]["kinopoisk"]["attempts"], 2)

    def test_non_transient_errors_are_not_retried(self):
        calls = [0]
        def fetch(*args):
            calls[0] += 1
            raise ValueError("bad input")
        wrapped = QuotaAwareFetcher(
            fetch, provider="mdblist", ledger_path=self.ledger,
            daily_limit=10, per_run_limit=10, min_interval_seconds=0,
            clock=self.clock, sleep=self.sleep,
        )
        with self.assertRaises(ValueError):
            wrapped(1, "policy")
        self.assertEqual(calls[0], 1)

    def test_minimum_interval_is_enforced(self):
        wrapped = QuotaAwareFetcher(
            lambda *args: {"ok": True}, provider="mdblist",
            ledger_path=self.ledger, daily_limit=10, per_run_limit=10,
            min_interval_seconds=1.5, clock=self.clock, sleep=self.sleep,
        )
        wrapped(1)
        wrapped(2)
        self.assertIn(1.5, self.sleeps)


if __name__ == "__main__":
    unittest.main()
