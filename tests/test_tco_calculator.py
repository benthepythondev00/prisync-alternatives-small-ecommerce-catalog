"""Unit tests for the Prisync alternatives TCO calculator and README hygiene."""

from __future__ import annotations

import importlib.util
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT_PATH = ROOT / "scripts" / "tco_calculator.py"
README_PATH = ROOT / "README.md"

spec = importlib.util.spec_from_file_location("tco_calculator", SCRIPT_PATH)
assert spec and spec.loader
tco = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tco)


class TestTCOCalculator(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.data = tco.load_vendors(ROOT / "data" / "vendors.json")
        cls.by_id = {v["id"]: v for v in cls.data["vendors"]}

    def test_50_skus_pricefy_is_free(self) -> None:
        res = tco.evaluate_vendor(self.by_id["pricefy"], skus=50, competitors=3)
        self.assertEqual(res["monthly_usd"], 0)
        self.assertEqual(res["tier"], "Free")

    def test_500_skus_with_api_prisync_applies_20_pct_surcharge(self) -> None:
        res = tco.evaluate_vendor(self.by_id["prisync"], skus=500, competitors=3, need_api=True)
        self.assertEqual(res["tier"], "Premium (URL-Based)")
        self.assertAlmostEqual(res["monthly_usd"], 238.80, places=2)

    def test_500_skus_with_map_and_api_prisync_platinum(self) -> None:
        res = tco.evaluate_vendor(self.by_id["prisync"], skus=500, competitors=3, need_api=True, need_map=True)
        self.assertEqual(res["tier"], "Platinum (URL-Based)")
        self.assertAlmostEqual(res["monthly_usd"], 478.80, places=2)

    def test_500_skus_pricesentry_starter_includes_api_and_map(self) -> None:
        res = tco.evaluate_vendor(self.by_id["pricesentry"], skus=500, competitors=3, need_api=True, need_map=True)
        self.assertEqual(res["tier"], "Starter")
        self.assertEqual(res["monthly_usd"], 49)

    def test_pricesentry_honestly_reports_no_repricing(self) -> None:
        res = tco.evaluate_vendor(self.by_id["pricesentry"], skus=500, competitors=3, need_repricing=True)
        self.assertIsNone(res["monthly_usd"])
        self.assertIn("no automated repricing", res["note"])

    def test_websitechange_multiplies_by_competitors(self) -> None:
        # 500 SKUs x 3 competitors = 1,500 pages -> Enterprise ($1,199/mo monthly, $599/mo annual)
        res_m = tco.evaluate_vendor(self.by_id["websitechange"], skus=500, competitors=3, billing="monthly")
        res_a = tco.evaluate_vendor(self.by_id["websitechange"], skus=500, competitors=3, billing="annual")
        self.assertEqual(res_m["tier"], "Enterprise")
        self.assertEqual(res_m["monthly_usd"], 1199)
        self.assertEqual(res_a["monthly_usd"], 599)

    def test_benchmark_table_renders_all_scenarios(self) -> None:
        rows = tco.run_benchmark(self.data, billing="monthly")
        self.assertEqual(len(rows), 6)
        md = tco.format_benchmark_markdown(rows)
        self.assertIn("$238.80/mo", md)
        self.assertIn("$49/mo", md)
        self.assertIn("$0/mo", md)


class TestReadmeHygiene(unittest.TestCase):
    def test_upfront_disclosure_present(self) -> None:
        text = README_PATH.read_text(encoding="utf-8")
        self.assertIn("Disclosure: I built and run", text[:600])

    def test_no_em_or_en_dashes(self) -> None:
        text = README_PATH.read_text(encoding="utf-8")
        self.assertNotIn("\u2014", text, "README must not contain em dashes")
        self.assertNotIn("\u2013", text, "README must not contain en dashes")

    def test_no_banned_ai_slop_words(self) -> None:
        text = README_PATH.read_text(encoding="utf-8").lower()
        for word in ("delve", "seamless", "leverage", "game-changer", "unlock", "tapestry"):
            self.assertIsNone(re.search(rf"\b{re.escape(word)}\b", text), f"Banned AI slop word found: {word}")


if __name__ == "__main__":
    unittest.main()
