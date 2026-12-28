import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import claimcheck


ROOT = Path(__file__).resolve().parent
EXAMPLES = ROOT / "examples"
HEADER = "metric,group,value,unit,split\n"
ROWS = "score,A,0.84,ratio,test\nscore,B,80,%,test\n"
BASE = {"id": "x", "metric": "score", "group": "A", "value": 84, "unit": "%"}


class ClaimTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.csv = self.root / "input.csv"
        self.claims = self.root / "claims.json"
        self.csv.write_text(HEADER + ROWS, encoding="utf-8-sig")
        self.claims.write_text(json.dumps([BASE]), encoding="utf-8-sig")

    def one(self, rows=ROWS, **changes):
        self.csv.write_text(HEADER + rows, encoding="utf-8")
        self.claims.write_text(json.dumps([{**BASE, **changes}]), encoding="utf-8")
        return claimcheck.check(self.csv, self.claims)["results"][0]

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(ROOT / "claimcheck.py"),
                               str(self.csv), str(self.claims), *args],
                              cwd=self.root, capture_output=True, encoding="utf-8")

    def test_relative_is_not_percentage_points(self):
        relative = self.one(kind="relative", baseline="B", value=4)
        self.assertEqual(relative["status"], "contradicted")
        self.assertEqual(relative["observed"], "5")
        self.assertIn("4 pp", relative["reason"])
        pp = self.one(kind="pp", baseline="B", value=4, unit="pp")
        self.assertEqual(pp["status"], "supported")
        self.assertEqual(pp["evidence"]["baseline"][0]["line"], 3)

    def test_rate_units_must_be_explicit(self):
        for kind, unit in [("relative", "pp"), ("pp", "%"), ("delta", "%")]:
            with self.subTest(kind=kind):
                self.assertEqual(self.one(kind=kind, baseline="B", unit=unit)["status"],
                                 "unit_mismatch")

    def test_delta_and_decrease_across_scales(self):
        rows = "score,A,0.15,s,test\nscore,B,200,ms,test\n"
        self.assertEqual(self.one(rows, kind="delta", baseline="B", value=-50,
                                  unit="ms")["status"], "supported")
        self.assertEqual(self.one(rows, kind="relative", baseline="B",
                                  value=-25)["observed"], "-25")

    def test_unrelated_and_literal_units(self):
        rows = "score,A,9,J,test\nscore,B,8,g,test\n"
        self.assertEqual(self.one(rows, unit="J", value=9)["status"], "supported")
        self.assertEqual(self.one(rows, kind="relative", baseline="B")["status"],
                         "unit_mismatch")
        self.assertEqual(self.one(rows, kind="pp", baseline="B", unit="pp")["status"],
                         "unit_mismatch")

    def test_no_nonpositive_denominator(self):
        for n in ("0", "-1"):
            rows = ROWS.replace("80", n)
            r = self.one(rows, kind="relative", baseline="B")
            self.assertEqual(r["status"], "undefined")
            self.assertIsNone(r["observed"])

    def test_no_cross_split_comparisons(self):
        rows = ROWS.replace("80,%,test", "80,%,dev")
        r = self.one(rows, kind="relative", baseline="B")
        self.assertEqual(r["status"], "missing")
        self.assertIn("split", r["reason"])

    def test_no_silent_aggregation(self):
        rows = ROWS + "score,A,95,%,dev\n"
        self.assertEqual(self.one(rows)["status"], "ambiguous")
        self.assertEqual(self.one(rows, where={"split": "test"})["status"], "supported")
        self.assertEqual(self.one(ROWS + ROWS, where={"split": "test"})["status"], "ambiguous")

    def test_no_assumption_about_missing_rows_or_blanks(self):
        self.assertEqual(self.one(group="C")["status"], "missing")
        self.assertEqual(self.one(kind="relative", baseline="C")["status"], "missing")
        for data in ("", "score,A,,%,test", "score,A,84,,test", "score,A,84,%,"):
            self.assertEqual(self.one(data)["status"], "missing")

    def test_exact_comparisons_and_inclusive_tolerance(self):
        for op in ("=", ">=", "<=", ">", "<"):
            expected = "supported" if "=" in op else "contradicted"
            self.assertEqual(self.one(op=op)["status"], expected)
        self.assertEqual(self.one(value="84.1", tolerance=0.1)["status"], "supported")
        self.assertEqual(self.one(value="84.10000000000000001", tolerance="0.1")["status"],
                         "contradicted")

    def test_rounded_display_is_not_used_for_equality(self):
        rows = "score,A,4,g,test\nscore,B,3,g,test\n"
        r = self.one(rows, kind="relative", baseline="B", value="33.33333333333333")
        self.assertTrue(r["observed"].startswith("~"))
        self.assertEqual(r["status"], "contradicted")

    def test_invalid_claims_fail_loudly(self):
        for changes in ({"value": True}, {"tolerance": -1}, {"op": "<", "tolerance": 1},
                        {"value": "Infinity"}, {"kind": "relative"}, {"unit": ""},
                        {"kind": "pp", "baseline": "A"}, {"where": {"typo": "test"}},
                        {"unexpected": 1}, {"op": "~"}, {"value": None}, {"value": "8_4"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.one(**changes)

    def test_invalid_json_schema(self):
        for text in ("[]", "{}", '[{"id":"a","id":"b"}]', json.dumps([BASE, BASE])):
            self.claims.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError):
                claimcheck.check(self.csv, self.claims)

    def test_malformed_csv(self):
        for text in ("", "group,metric,value\n", HEADER.strip() + ",unit\n",
                     HEADER + "score,A,NaN,%,test", HEADER + "score,A,84"):
            self.csv.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError):
                claimcheck.check(self.csv, self.claims)

    def test_cli_bom_and_machine_stdout(self):
        proc = self.cli("--json", "-")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["summary"]["supported"], 1)

    def test_cli_examples_and_reports(self):
        self.csv = EXAMPLES / "results.csv"
        self.claims = EXAMPLES / "claims.json"
        proc = self.cli("--json", "out.json", "--html", "out.html")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("[contradicted] C02", proc.stdout)
        report = json.loads((self.root / "out.json").read_text(encoding="utf-8"))
        self.assertEqual(report["summary"], {"supported": 3, "contradicted": 2, "missing": 1,
                                             "ambiguous": 1, "unit_mismatch": 1, "undefined": 0})
        html = (self.root / "out.html").read_text(encoding="utf-8")
        self.assertIn("Baseline / CSV 2", html)
        self.assertNotIn("https://", html)

    def test_cli_rejects_path_collisions_and_bad_data(self):
        original = self.csv.read_bytes()
        for args in [("--html", str(self.csv)), ("--json", "a", "--html", "./a")]:
            self.assertEqual(self.cli(*args).returncode, 2)
        self.assertEqual(original, self.csv.read_bytes())
        self.claims.write_text("{", encoding="utf-8")
        proc = self.cli()
        self.assertEqual(proc.returncode, 2)
        self.assertNotIn("Traceback", proc.stderr)

    def test_chinese_and_html_escaping(self):
        self.one(id="精度<script>alert(1)</script>")
        data = claimcheck.check(self.csv, self.claims)
        self.assertEqual(json.loads(self.cli("--json", "-").stdout), data)
        html = claimcheck.render_html(data, claimcheck.describe)
        self.assertIn("精度&lt;script&gt;", html)
        self.assertNotIn("<script>alert", html)

    def test_exercise_keeps_the_missing_baseline(self):
        self.csv = EXAMPLES / "results.csv"
        claims = json.loads((EXAMPLES / "claims.json").read_text(encoding="utf-8"))
        by_id = {c["id"]: c for c in claims}
        by_id["C02"]["value"] = 5
        by_id["C07"]["where"] = {"split": "validation"}
        by_id["C08"]["unit"] = "ms"
        for supported in (6, 7):
            if supported == 7:
                by_id["C05"].update(op="=", value=150)
            self.claims.write_text(json.dumps(claims), encoding="utf-8")
            stats = claimcheck.check(self.csv, self.claims)["summary"]
            self.assertEqual(stats["supported"], supported)
            self.assertEqual(stats["contradicted"], 7 - supported)
            self.assertEqual(stats["missing"], 1)


if __name__ == "__main__":
    unittest.main()
