"""S13.8.02: guard the benchmark's published sample counts and denominators."""
import copy
import json
import unittest
from pathlib import Path

from scripts.flag_benchmark_validation import validate_report


FLAGS = {"zero_value", "lookalike_address", "lookalike_token", "dust_token", "unlisted_token_contract", "advert_token"}
DOCS = Path(__file__).resolve().parents[2] / "docs" / "benchmarks"


class FlagBenchmarkValidationTests(unittest.TestCase):
    def setUp(self):
        self.report = json.loads((DOCS / "flags.json").read_text())

    def test_published_samples_reconcile(self):
        for name in ("flags.json", "flags_tron.json"):
            with self.subTest(name=name):
                validate_report(json.loads((DOCS / name).read_text()), FLAGS)

    def test_mismatched_totals_fail(self):
        for field in ("rows_read", "wallets", "none_flagged"):
            with self.subTest(field=field):
                broken = copy.deepcopy(self.report)
                broken["groups"]["ordinary"][field] += 1
                with self.assertRaises(ValueError):
                    validate_report(broken, FLAGS)

    def test_wrong_row_warning_total_fails(self):
        self.report["groups"]["ordinary"]["rows_with"]["zero_value"] += 1
        with self.assertRaisesRegex(ValueError, "rows_with mismatch"):
            validate_report(self.report, FLAGS)

    def test_wrong_wallet_warning_total_fails(self):
        self.report["groups"]["ordinary"]["wallets_with"]["zero_value"] += 1
        with self.assertRaisesRegex(ValueError, "wallets_with mismatch"):
            validate_report(self.report, FLAGS)

    def test_duplicate_address_across_groups_fails(self):
        self.report["groups"]["ordinary"]["details"][0]["address"] = self.report["groups"]["sanctioned"]["details"][0]["address"]
        with self.assertRaisesRegex(ValueError, "duplicate wallet"):
            validate_report(self.report, FLAGS)

    def test_duplicate_address_within_group_fails(self):
        group = self.report["groups"]["ordinary"]
        group["details"][1]["address"] = group["details"][0]["address"]
        with self.assertRaisesRegex(ValueError, "duplicate wallet"):
            validate_report(self.report, FLAGS)

    def test_invalid_per_wallet_warning_fails(self):
        wallet = self.report["groups"]["ordinary"]["details"][0]
        wallet["flags"]["zero_value"] = wallet["rows"] + 1
        with self.assertRaisesRegex(ValueError, "invalid warning row count"):
            validate_report(self.report, FLAGS)

    def test_false_payment_details_fail_even_when_counts_reconcile(self):
        report = json.loads((DOCS / "flags_tron.json").read_text(encoding="utf-8"))
        first = next(p for w in report["groups"]["sanctioned"]["details"] for p in w["value_to_lookalike"])
        for change in ({"tx_hash": " "}, {"amount": "0"}, {"amount": "NaN"}, {"status": "failed"},
                       {"looks_like": []}, {"looks_like": [first["to"]]}, {"looks_like": ["another"]}):
            with self.subTest(change=change):
                original = first.copy()
                first.update(change)
                with self.assertRaises(ValueError):
                    validate_report(report, FLAGS)
                first.clear()
                first.update(original)

    def test_wrong_percentage_fails(self):
        self.report["percent_of_wallets"]["zero_value"]["ordinary"] = 99.9
        with self.assertRaisesRegex(ValueError, "percent_of_wallets mismatch"):
            validate_report(self.report, FLAGS)

    def test_empty_group_preserves_unknown_percentage(self):
        group = self.report["groups"]["ordinary"]
        group.update(wallets=0, rows_read=0, none_flagged=0, wallets_with={}, rows_with={}, details=[])
        for shares in self.report["percent_of_wallets"].values():
            shares["ordinary"] = None
        validate_report(self.report, FLAGS)
        broken = copy.deepcopy(self.report)
        broken["percent_of_wallets"]["zero_value"]["ordinary"] = 0
        with self.assertRaisesRegex(ValueError, "percent_of_wallets mismatch"):
            validate_report(broken, FLAGS)
