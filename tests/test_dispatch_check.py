#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""microgrid-dispatch-check 标准库 unittest 测试套件。

运行：py -3 -m unittest discover -s tests -v
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import dispatch_check as dc  # noqa: E402

VALID_PERIODS = [
    {
        "period": 1,
        "start": "00:00",
        "end": "01:00",
        "duration_h": 1.0,
        "load_kw": 500,
        "pv_kw": 200,
        "grid_buy_kw": 400,
        "battery_charge_kw": 100,
        "soc_pct": 59.5,
    },
    {
        "period": 2,
        "start": "01:00",
        "end": "02:00",
        "duration_h": 1.0,
        "load_kw": 600,
        "pv_kw": 400,
        "grid_buy_kw": 100,
        "battery_discharge_kw": 100,
        "soc_pct": 48.9737,
    },
    {
        "period": 3,
        "start": "02:00",
        "end": "03:00",
        "duration_h": 1.0,
        "load_kw": 400,
        "pv_kw": 200,
        "wind_kw": 100,
        "battery_discharge_kw": 100,
        "soc_pct": 38.4474,
    },
    {
        "period": 4,
        "start": "03:00",
        "end": "04:00",
        "duration_h": 1.0,
        "load_kw": 300,
        "grid_buy_kw": 500,
        "battery_charge_kw": 200,
        "soc_pct": 57.4474,
    },
]

VALID_ARGS = [
    "--capacity-kwh", "1000",
    "--soc-init", "50",
    "--soc-min", "10",
    "--soc-max", "90",
    "--max-charge-kw", "300",
    "--max-discharge-kw", "300",
    "--eta-charge", "0.95",
    "--eta-discharge", "0.95",
    "--grid-import-limit-kw", "800",
    "--grid-export-limit-kw", "500",
    "--reserve-discharge-kw", "50",
    "--reserve-charge-kw", "50",
    "--reserve-soc-kwh", "50",
]

VALID_CSV = (
    "period,start,end,duration_h,load_kw,pv_kw,wind_kw,diesel_kw,other_kw,grid_buy_kw,grid_sell_kw,"
    "battery_charge_kw,battery_discharge_kw,curtail_kw,load_shed_kw,soc_pct\n"
    "1,00:00,01:00,1.0,500,200,0,0,0,400,0,100,0,0,0,59.5\n"
    "2,01:00,02:00,1.0,600,400,0,0,0,100,0,0,100,0,0,48.9737\n"
    "3,02:00,03:00,1.0,400,200,100,0,0,0,0,0,100,0,0,38.4474\n"
    "4,03:00,04:00,1.0,300,0,0,0,0,500,0,200,0,0,0,57.4474\n"
)


def run_cli(args):
    """进程内调用 dispatch_check.main，捕获 stdout/stderr 与退出码。"""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = dc.main([str(a) for a in args])
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else (0 if exc.code in (None, "") else 1)
    return code, out.getvalue(), err.getvalue()


def rule_ids(report):
    return [f["rule_id"] for f in report["findings"]]


def by_rule(report, rid):
    return [f for f in report["findings"] if f["rule_id"] == rid]


def p1(**kw):
    """构造一个时段的 dict（默认 1 h、负荷 0），只写入显式给出的字段。"""
    base = {"period": 1, "duration_h": 1.0, "load_kw": 0.0}
    base.update(kw)
    return base


class CliTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmpdir = Path(self._tmp.name)

    def write_text(self, name, text):
        path = self.tmpdir / name
        path.write_text(text, encoding="utf-8")
        return path

    def write_json(self, name, data):
        return self.write_text(name, json.dumps(data, ensure_ascii=False))

    def check_json(self, data, extra=None, expect_code=None):
        path = self.write_json("plan.json", data)
        code, out, err = run_cli([path, "--json"] + list(extra or []))
        report = json.loads(out) if out.strip() else None
        if expect_code is not None:
            self.assertEqual(code, expect_code, msg=f"stderr={err!r} out={out[:400]!r}")
        return code, report, out, err

    def check_csv(self, text, extra=None, expect_code=None):
        path = self.write_text("plan.csv", text)
        code, out, err = run_cli([path, "--json"] + list(extra or []))
        report = json.loads(out) if out.strip() else None
        if expect_code is not None:
            self.assertEqual(code, expect_code, msg=f"stderr={err!r} out={out[:400]!r}")
        return code, report, out, err


class TestParsingHelpers(unittest.TestCase):
    def test_parse_clock(self):
        self.assertEqual(dc.parse_clock("00:00"), (0.0, None))
        self.assertEqual(dc.parse_clock("01:30"), (90.0, None))
        self.assertEqual(dc.parse_clock("24:00"), (1440, None))
        self.assertEqual(dc.parse_clock("23:59:30"), (1439.5, None))
        self.assertEqual(dc.parse_clock(""), (None, None))
        self.assertEqual(dc.parse_clock(None), (None, None))
        self.assertIsNotNone(dc.parse_clock("24:01")[1])
        self.assertIsNotNone(dc.parse_clock("25:00")[1])
        self.assertIsNotNone(dc.parse_clock("1:5")[1])
        self.assertIsNotNone(dc.parse_clock("12:60")[1])
        self.assertIsNotNone(dc.parse_clock(90)[1])

    def test_to_float(self):
        self.assertEqual(dc.to_float("1e3"), (1000.0, None))
        self.assertEqual(dc.to_float(" 2.5 "), (2.5, None))
        self.assertEqual(dc.to_float(3), (3.0, None))
        self.assertIsNotNone(dc.to_float("nan")[1])
        self.assertIsNotNone(dc.to_float("inf")[1])
        self.assertIsNotNone(dc.to_float(True)[1])
        self.assertIsNotNone(dc.to_float("")[1])
        self.assertIsNotNone(dc.to_float("abc")[1])
        self.assertIsNotNone(dc.to_float(None)[1])
        self.assertIsNotNone(dc.to_float(["1"])[1])


class TestValidPlans(CliTestCase):
    def test_valid_multiperiod_json_zero_violations(self):
        code, report, _, _ = self.check_json({"periods": VALID_PERIODS}, VALID_ARGS + ["--soc-end", "57.45"], expect_code=0)
        self.assertEqual(report["verdict"], "pass")
        self.assertFalse(report["failed"])
        self.assertEqual(report["summary"]["violation_count"], 0)
        self.assertEqual(report["summary"]["max_severity"], "none")
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["not_evaluated"], [])
        s = report["summary"]
        self.assertEqual(s["period_count"], 4)
        self.assertEqual(s["checked_period_count"], 4)
        self.assertAlmostEqual(s["total_load_kwh"], 1800.0)
        self.assertAlmostEqual(s["total_pv_kwh"], 800.0)
        self.assertAlmostEqual(s["total_wind_kwh"], 100.0)
        self.assertAlmostEqual(s["total_renewable_kwh"], 900.0)
        self.assertAlmostEqual(s["total_grid_buy_kwh"], 1000.0)
        self.assertAlmostEqual(s["total_grid_sell_kwh"], 0.0)
        self.assertAlmostEqual(s["total_battery_charge_kwh"], 300.0)
        self.assertAlmostEqual(s["total_battery_discharge_kwh"], 200.0)
        self.assertAlmostEqual(s["battery_throughput_kwh"], 500.0)
        self.assertAlmostEqual(s["soc_init_pct"], 50.0)
        self.assertAlmostEqual(s["soc_final_pct"], 57.447368, places=5)
        self.assertAlmostEqual(s["soc_min_seen_pct"], 38.447368, places=5)
        self.assertAlmostEqual(s["soc_max_seen_pct"], 59.5, places=5)
        self.assertAlmostEqual(s["max_abs_balance_residual_kw"], 0.0, places=6)
        soc_ends = [p["soc_end_pct"] for p in report["periods"]]
        self.assertAlmostEqual(soc_ends[0], 59.5, places=5)
        self.assertAlmostEqual(soc_ends[1], 48.973684, places=5)
        self.assertAlmostEqual(soc_ends[2], 38.447368, places=5)
        self.assertAlmostEqual(soc_ends[3], 57.447368, places=5)
        self.assertEqual([p["period"] for p in report["periods"]], [1, 2, 3, 4])
        self.assertTrue(all(p["balance_ok"] for p in report["periods"]))

    def test_valid_csv_matches_json(self):
        code_j, rep_j, _, _ = self.check_json({"periods": VALID_PERIODS}, VALID_ARGS + ["--soc-end", "57.45"], expect_code=0)
        code_c, rep_c, _, _ = self.check_csv(VALID_CSV, VALID_ARGS + ["--soc-end", "57.45"], expect_code=0)
        self.assertEqual(rep_c["input"]["format"], "csv")
        self.assertEqual(rep_c["summary"]["violation_count"], 0)
        for key in ("total_load_kwh", "total_grid_buy_kwh", "soc_final_pct", "total_battery_charge_kwh"):
            self.assertAlmostEqual(rep_j["summary"][key], rep_c["summary"][key], places=6)
        self.assertEqual([p["row"] for p in rep_c["periods"]], [2, 3, 4, 5])
        self.assertAlmostEqual(rep_c["periods"][0]["soc_end_pct"], 59.5, places=5)

    def test_json_top_level_list_and_auto_period(self):
        data = [
            {"duration_h": 1.0, "load_kw": 100, "grid_buy_kw": 100},
            {"duration_h": 0.5, "load_kw": 100, "grid_buy_kw": 100},
        ]
        code, report, _, _ = self.check_json(data, expect_code=0)
        self.assertEqual(report["findings"], [])
        self.assertEqual([p["period"] for p in report["periods"]], [1, 2])
        self.assertAlmostEqual(report["summary"]["total_load_kwh"], 150.0)

    def test_diesel_and_other_sources_balance(self):
        data = [p1(load_kw=100, pv_kw=20, diesel_kw=30, other_kw=50)]
        code, report, _, _ = self.check_json(data, expect_code=0)
        self.assertEqual(report["findings"], [])
        self.assertAlmostEqual(report["summary"]["total_diesel_kwh"], 30.0)
        self.assertAlmostEqual(report["summary"]["total_other_kwh"], 50.0)

    def test_curtailment_recorded_zero_findings(self):
        data = [p1(load_kw=300, pv_kw=500, curtail_kw=200)]
        code, report, _, _ = self.check_json(data, expect_code=0)
        self.assertEqual(report["findings"], [])
        self.assertAlmostEqual(report["summary"]["total_curtailment_kwh"], 200.0)
        self.assertEqual(len(report["events"]), 1)
        self.assertEqual(report["events"][0]["type"], "curtailment")
        self.assertAlmostEqual(report["events"][0]["energy_kwh"], 200.0)
        self.assertAlmostEqual(report["periods"][0]["balance_residual_kw"], 0.0)

    def test_load_shed_recorded_zero_findings(self):
        data = [p1(load_kw=500, pv_kw=300, load_shed_kw=200)]
        code, report, _, _ = self.check_json(data, expect_code=0)
        self.assertEqual(report["findings"], [])
        self.assertAlmostEqual(report["summary"]["total_load_shed_kwh"], 200.0)
        self.assertAlmostEqual(report["summary"]["total_served_load_kwh"], 300.0)
        self.assertEqual(report["events"][0]["type"], "load_shed")

    def test_extra_fields_and_meta_ignored(self):
        payload = {
            "meta": {"author": "none", "units": "kW"},
            "note": "ignored",
            "periods": [{"period": 1, "duration_h": 1.0, "load_kw": 100, "grid_buy_kw": 100, "unknown_col": 999}],
        }
        code, report, _, _ = self.check_json(payload, expect_code=0)
        self.assertEqual(report["findings"], [])


class TestBalanceAndNegative(CliTestCase):
    def test_balance_residual_deficit_csv_row_number(self):
        csv_text = "period,duration_h,load_kw,pv_kw,grid_buy_kw\n1,1.0,100,50,30\n"
        code, report, _, _ = self.check_csv(csv_text, expect_code=1)
        self.assertEqual(rule_ids(report), ["BAL-001"])
        f = report["findings"][0]
        self.assertEqual(f["severity"], "error")
        self.assertEqual(f["period"], 1)
        self.assertEqual(f["row"], 2)
        self.assertAlmostEqual(f["actual"], -20.0)
        self.assertAlmostEqual(f["limit"], 0.1)
        self.assertEqual(f["unit"], "kW")
        self.assertIn("BAL-001", report["summary"]["rule_counts"])
        self.assertEqual(report["verdict"], "fail")

    def test_balance_residual_surplus(self):
        code, report, _, _ = self.check_json([p1(load_kw=50, pv_kw=100)], expect_code=1)
        self.assertEqual(rule_ids(report), ["BAL-001"])
        self.assertAlmostEqual(report["findings"][0]["actual"], 50.0)
        self.assertIn("供给盈余", report["findings"][0]["message"])

    def test_balance_tolerance_absolute_and_relative(self):
        data = [p1(load_kw=100000, pv_kw=99950)]
        code, report, _, _ = self.check_json(data, expect_code=1)
        self.assertEqual(rule_ids(report), ["BAL-001"])
        code, report, _, _ = self.check_json(data, ["--balance-tol-kw", "60"], expect_code=0)
        self.assertEqual(report["findings"], [])
        code, report, _, _ = self.check_json(data, ["--balance-tol-rel", "0.001"], expect_code=0)
        self.assertEqual(report["findings"], [])
        # 相对容差 0.0001 → 10 kW < 50 kW，仍应报
        code, report, _, _ = self.check_json(data, ["--balance-tol-rel", "0.0001"], expect_code=1)
        self.assertEqual(rule_ids(report), ["BAL-001"])

    def test_negative_load(self):
        code, report, _, _ = self.check_json([p1(load_kw=-10)], expect_code=1)
        self.assertIn("NEG-001", rule_ids(report))
        f = by_rule(report, "NEG-001")[0]
        self.assertAlmostEqual(f["actual"], -10.0)
        self.assertEqual(f["field"], "load_kw")

    def test_negative_power_field(self):
        code, report, _, _ = self.check_json([p1(load_kw=100, pv_kw=-5, grid_buy_kw=105)], expect_code=1)
        self.assertEqual(rule_ids(report), ["NEG-002"])
        f = report["findings"][0]
        self.assertEqual(f["field"], "pv_kw")
        self.assertAlmostEqual(f["actual"], -5.0)

    def test_curtail_negative(self):
        code, report, _, _ = self.check_json([p1(load_kw=100, pv_kw=100, curtail_kw=-1, grid_sell_kw=1)], expect_code=1)
        self.assertEqual(rule_ids(report), ["CURT-001"])
        self.assertAlmostEqual(report["findings"][0]["actual"], -1.0)

    def test_load_shed_negative(self):
        code, report, _, _ = self.check_json([p1(load_kw=100, pv_kw=100, grid_buy_kw=1, load_shed_kw=-1)], expect_code=1)
        self.assertEqual(rule_ids(report), ["SHED-001"])
        self.assertAlmostEqual(report["findings"][0]["actual"], -1.0)

    def test_curtail_exceeds_renewable_warn(self):
        data = [p1(load_kw=100, pv_kw=50, curtail_kw=80, grid_buy_kw=130)]
        code, report, _, _ = self.check_json(data, expect_code=0)
        self.assertEqual(rule_ids(report), ["CURT-002"])
        self.assertEqual(report["findings"][0]["severity"], "warn")
        self.assertEqual(report["summary"]["max_severity"], "warn")
        self.assertAlmostEqual(report["findings"][0]["actual"], 80.0)
        self.assertAlmostEqual(report["findings"][0]["limit"], 50.0)
        code, report, _, _ = self.check_json(data, ["--fail-on", "warn"], expect_code=1)
        self.assertEqual(report["verdict"], "fail")

    def test_load_shed_exceeds_load_warn(self):
        data = [p1(load_kw=50, load_shed_kw=60, grid_sell_kw=10)]
        code, report, _, _ = self.check_json(data, expect_code=0)
        self.assertEqual(rule_ids(report), ["SHED-002"])
        self.assertEqual(report["findings"][0]["severity"], "warn")


class TestBatteryAndSoc(CliTestCase):
    def test_charge_over_limit(self):
        data = [p1(load_kw=100, grid_buy_kw=200, battery_charge_kw=100)]
        code, report, _, _ = self.check_json(data, ["--max-charge-kw", "50"], expect_code=1)
        self.assertEqual(rule_ids(report), ["BATT-001"])
        f = report["findings"][0]
        self.assertAlmostEqual(f["actual"], 100.0)
        self.assertAlmostEqual(f["limit"], 50.0)
        self.assertEqual(f["field"], "battery_charge_kw")

    def test_discharge_over_limit(self):
        data = [p1(load_kw=100, grid_buy_kw=20, battery_discharge_kw=80)]
        code, report, _, _ = self.check_json(data, ["--max-discharge-kw", "50"], expect_code=1)
        self.assertEqual(rule_ids(report), ["BATT-002"])
        f = report["findings"][0]
        self.assertAlmostEqual(f["actual"], 80.0)
        self.assertAlmostEqual(f["limit"], 50.0)

    def test_simultaneous_charge_discharge(self):
        data = [p1(load_kw=100, grid_buy_kw=100, battery_charge_kw=10, battery_discharge_kw=10)]
        code, report, _, _ = self.check_json(data, expect_code=1)
        self.assertEqual(rule_ids(report), ["BATT-003"])
        self.assertEqual(by_rule(report, "BATT-003")[0]["severity"], "error")
        allow_args = [
            "--allow-simultaneous-charge-discharge",
            "--capacity-kwh", "1000",
            "--soc-init", "50",
            "--max-charge-kw", "300",
            "--max-discharge-kw", "300",
        ]
        code, report, _, _ = self.check_json(data, allow_args, expect_code=0)
        self.assertEqual(report["findings"], [])

    def test_soc_upper_bound_exceeded(self):
        data = [p1(load_kw=100, grid_buy_kw=200, battery_charge_kw=100)]
        args = ["--capacity-kwh", "1000", "--soc-init", "85", "--eta-charge", "1", "--eta-discharge", "1"]
        code, report, _, _ = self.check_json(data, args, expect_code=1)
        self.assertEqual(rule_ids(report), ["SOC-001"])
        f = report["findings"][0]
        self.assertAlmostEqual(f["actual"], 95.0, places=6)
        self.assertAlmostEqual(f["limit"], 90.0, places=6)
        self.assertAlmostEqual(report["summary"]["soc_final_pct"], 95.0, places=6)

    def test_soc_lower_bound_exceeded(self):
        data = [p1(load_kw=100, grid_buy_kw=50, battery_discharge_kw=50)]
        args = ["--capacity-kwh", "1000", "--soc-init", "12", "--eta-charge", "1", "--eta-discharge", "1"]
        code, report, _, _ = self.check_json(data, args, expect_code=1)
        self.assertEqual(rule_ids(report), ["SOC-002"])
        f = report["findings"][0]
        self.assertAlmostEqual(f["actual"], 7.0, places=6)
        self.assertAlmostEqual(f["limit"], 10.0, places=6)

    def test_soc_exact_upper_bound_and_power_limits_no_finding(self):
        data = [p1(load_kw=5, grid_buy_kw=10, battery_charge_kw=5)]
        args = [
            "--capacity-kwh", "1000",
            "--soc-min", "10",
            "--soc-max", "90",
            "--soc-init", "89.5",
            "--eta-charge", "1",
            "--eta-discharge", "1",
            "--max-charge-kw", "5",
            "--grid-import-limit-kw", "10",
        ]
        code, report, _, _ = self.check_json(data, args, expect_code=0)
        self.assertEqual(report["findings"], [])
        self.assertAlmostEqual(report["summary"]["soc_final_pct"], 90.0, places=6)

    def test_soc_exact_lower_bound_and_discharge_limit_no_finding(self):
        data = [p1(load_kw=10, pv_kw=5, battery_discharge_kw=5)]
        args = [
            "--capacity-kwh", "1000",
            "--soc-min", "10",
            "--soc-max", "90",
            "--soc-init", "10.5",
            "--eta-charge", "1",
            "--eta-discharge", "1",
            "--max-discharge-kw", "5",
        ]
        code, report, _, _ = self.check_json(data, args, expect_code=0)
        self.assertEqual(report["findings"], [])
        self.assertAlmostEqual(report["summary"]["soc_final_pct"], 10.0, places=6)

    def test_soc_echo_mismatch(self):
        periods = json.loads(json.dumps(VALID_PERIODS))
        periods[1]["soc_pct"] = 50.0
        code, report, _, _ = self.check_json({"periods": periods}, VALID_ARGS, expect_code=1)
        self.assertEqual(rule_ids(report), ["SOC-004"])
        f = report["findings"][0]
        self.assertEqual(f["period"], 2)
        self.assertAlmostEqual(f["actual"], 50.0)
        self.assertAlmostEqual(f["limit"], 48.973684, places=4)
        self.assertIn("SOC-004", report["summary"]["rule_counts"])

    def test_soc_echo_tolerance_boundary(self):
        base = {"duration_h": 1.0, "load_kw": 100, "grid_buy_kw": 200, "battery_charge_kw": 100}
        args = ["--capacity-kwh", "1000", "--soc-init", "50", "--eta-charge", "1", "--eta-discharge", "1"]
        data_ok = [p1(soc_pct=60.5, **base)]
        code, report, _, _ = self.check_json(data_ok, args, expect_code=0)
        self.assertEqual(report["findings"], [])
        data_bad = [p1(soc_pct=60.51, **base)]
        code, report, _, _ = self.check_json(data_bad, args, expect_code=1)
        self.assertEqual(rule_ids(report), ["SOC-004"])

    def test_initial_soc_out_of_bounds(self):
        data = [p1(load_kw=100, grid_buy_kw=100)]
        args = ["--capacity-kwh", "1000", "--soc-init", "5", "--soc-min", "10", "--soc-max", "90", "--eta-charge", "1", "--eta-discharge", "1"]
        code, report, _, _ = self.check_json(data, args, expect_code=1)
        soc3 = by_rule(report, "SOC-003")
        self.assertEqual(len(soc3), 1)
        self.assertEqual(soc3[0]["period"], 0)
        self.assertIsNone(soc3[0]["row"])
        self.assertAlmostEqual(soc3[0]["actual"], 5.0)
        self.assertEqual(soc3[0]["limit"], [10.0, 90.0])

    def test_soc_end_target(self):
        code, report, _, _ = self.check_json({"periods": VALID_PERIODS}, VALID_ARGS + ["--soc-end", "60"], expect_code=1)
        self.assertEqual(rule_ids(report), ["SOC-005"])
        f = report["findings"][0]
        self.assertEqual(f["period"], 4)
        self.assertAlmostEqual(f["actual"], 57.447368, places=5)
        self.assertAlmostEqual(f["limit"], 60.0)
        code, report, _, _ = self.check_json({"periods": VALID_PERIODS}, VALID_ARGS + ["--soc-end", "57.4", "--soc-end-tol", "0.5"], expect_code=0)
        self.assertEqual(report["findings"], [])

    def test_cyclic_end_soc(self):
        p_ok = [
            p1(period=1, load_kw=100, grid_buy_kw=200, battery_charge_kw=100),
            {"period": 2, "duration_h": 1.0, "load_kw": 100, "battery_discharge_kw": 100},
        ]
        args = ["--capacity-kwh", "1000", "--soc-init", "50", "--eta-charge", "1", "--eta-discharge", "1", "--cyclic"]
        code, report, _, _ = self.check_json(p_ok, args, expect_code=0)
        self.assertEqual(report["findings"], [])
        self.assertAlmostEqual(report["summary"]["soc_final_pct"], 50.0, places=6)
        p_bad = [
            p1(period=1, load_kw=100, grid_buy_kw=200, battery_charge_kw=100),
            {"period": 2, "duration_h": 1.0, "load_kw": 100, "grid_buy_kw": 50, "battery_discharge_kw": 50},
        ]
        code, report, _, _ = self.check_json(p_bad, args, expect_code=1)
        self.assertEqual(rule_ids(report), ["SOC-006"])
        f = report["findings"][0]
        self.assertAlmostEqual(f["actual"], 55.0, places=6)
        self.assertAlmostEqual(f["limit"], 50.0, places=6)

    def test_efficiency_modes_charge(self):
        data = [p1(load_kw=100, grid_buy_kw=200, battery_charge_kw=100)]
        base = ["--capacity-kwh", "1000", "--soc-init", "50", "--eta-charge", "0.9", "--eta-discharge", "0.8"]
        expected = {"both": 59.0, "charge": 59.0, "discharge": 60.0, "none": 60.0}
        for mode, want in expected.items():
            code, report, _, _ = self.check_json(data, base + ["--eff-mode", mode], expect_code=0)
            self.assertAlmostEqual(report["summary"]["soc_final_pct"], want, places=6, msg=mode)

    def test_efficiency_modes_discharge(self):
        data = [p1(load_kw=100, battery_discharge_kw=100)]
        base = ["--capacity-kwh", "1000", "--soc-init", "50", "--eta-charge", "0.9", "--eta-discharge", "0.8"]
        expected = {"both": 37.5, "charge": 40.0, "discharge": 37.5, "none": 40.0}
        for mode, want in expected.items():
            code, report, _, _ = self.check_json(data, base + ["--eff-mode", mode], expect_code=0)
            self.assertAlmostEqual(report["summary"]["soc_final_pct"], want, places=6, msg=mode)

    def test_soc_declared_only_checked_without_init(self):
        data = [p1(load_kw=100, pv_kw=100, soc_pct=95)]
        code, report, _, _ = self.check_json(data, expect_code=1)
        self.assertEqual(rule_ids(report), ["SOC-001"])
        f = report["findings"][0]
        self.assertAlmostEqual(f["actual"], 95.0)
        self.assertEqual(f["field"], "soc_pct")
        ne_checks = {x["check"] for x in report["not_evaluated"]}
        self.assertIn("soc_recursion", ne_checks)
        self.assertIn("soc_echo", ne_checks)
        code, report, _, _ = self.check_json([p1(load_kw=100, pv_kw=100, soc_pct=50)], expect_code=0)
        self.assertEqual(report["findings"], [])

    def test_soc_end_skipped_without_recursion(self):
        data = [p1(load_kw=100, grid_buy_kw=100)]
        code, report, _, _ = self.check_json(data, ["--soc-end", "60", "--cyclic"], expect_code=0)
        self.assertEqual(report["findings"], [])
        ne_checks = {x["check"] for x in report["not_evaluated"]}
        self.assertIn("end_soc", ne_checks)
        self.assertIn("soc_recursion", ne_checks)

    def test_broken_duration_breaks_soc_chain(self):
        data = [
            {"period": 1, "duration_h": 0.0, "load_kw": 100, "grid_buy_kw": 200, "battery_charge_kw": 100},
            {"period": 2, "duration_h": 1.0, "load_kw": 100, "grid_buy_kw": 100},
        ]
        args = ["--capacity-kwh", "1000", "--soc-init", "50", "--eta-charge", "1", "--eta-discharge", "1"]
        code, report, _, _ = self.check_json(data, args, expect_code=1)
        self.assertEqual(rule_ids(report), ["TIME-001"])
        self.assertIsNone(report["periods"][0]["soc_end_pct"])
        self.assertIsNone(report["periods"][1]["soc_start_pct"])
        self.assertIsNone(report["summary"]["soc_final_pct"])


class TestGrid(CliTestCase):
    def test_grid_import_limit(self):
        data = [p1(load_kw=150, grid_buy_kw=150)]
        code, report, _, _ = self.check_json(data, ["--grid-import-limit-kw", "100"], expect_code=1)
        self.assertEqual(rule_ids(report), ["GRID-001"])
        f = report["findings"][0]
        self.assertAlmostEqual(f["actual"], 150.0)
        self.assertAlmostEqual(f["limit"], 100.0)
        self.assertEqual(f["field"], "grid_buy_kw")

    def test_grid_export_limit(self):
        data = [p1(load_kw=100, pv_kw=250, grid_sell_kw=150)]
        code, report, _, _ = self.check_json(data, ["--grid-export-limit-kw", "100"], expect_code=1)
        self.assertEqual(rule_ids(report), ["GRID-002"])
        f = report["findings"][0]
        self.assertAlmostEqual(f["actual"], 150.0)
        self.assertAlmostEqual(f["limit"], 100.0)
        self.assertEqual(f["field"], "grid_sell_kw")

    def test_grid_simultaneous_buy_sell(self):
        data = [p1(load_kw=100, pv_kw=100, grid_buy_kw=50, grid_sell_kw=50)]
        code, report, _, _ = self.check_json(data, expect_code=1)
        self.assertEqual(rule_ids(report), ["GRID-003"])
        self.assertEqual(by_rule(report, "GRID-003")[0]["severity"], "error")

    def test_grid_exact_limit_passes(self):
        args = ["--grid-import-limit-kw", "100", "--grid-export-limit-kw", "100"]
        code, report, _, _ = self.check_json([p1(load_kw=100, grid_buy_kw=100)], args, expect_code=0)
        self.assertEqual(report["findings"], [])
        code, report, _, _ = self.check_json([p1(load_kw=100, pv_kw=200, grid_sell_kw=100)], args, expect_code=0)
        self.assertEqual(report["findings"], [])

    def test_grid_limits_not_evaluated(self):
        code, report, _, _ = self.check_json([p1(load_kw=100, grid_buy_kw=100)], expect_code=0)
        ne_checks = {x["check"] for x in report["not_evaluated"]}
        self.assertIn("grid_import_limit", ne_checks)
        self.assertIn("grid_export_limit", ne_checks)
        self.assertIn("battery_power_limits", ne_checks)
        self.assertIn("reserve", ne_checks)


class TestReserve(CliTestCase):
    def test_reserve_all_three_insufficient(self):
        data = [p1(load_kw=100, grid_buy_kw=100)]
        args = [
            "--capacity-kwh", "1000",
            "--soc-init", "20",
            "--soc-min", "10",
            "--soc-max", "90",
            "--eta-charge", "1",
            "--eta-discharge", "1",
            "--max-charge-kw", "800",
            "--max-discharge-kw", "80",
            "--reserve-discharge-kw", "150",
            "--reserve-charge-kw", "800",
            "--reserve-soc-kwh", "150",
        ]
        code, report, _, _ = self.check_json(data, args, expect_code=1)
        self.assertEqual(sorted(rule_ids(report)), ["RES-001", "RES-002", "RES-003"])
        r1 = by_rule(report, "RES-001")[0]
        self.assertAlmostEqual(r1["actual"], 80.0)
        self.assertAlmostEqual(r1["limit"], 150.0)
        self.assertEqual(r1["unit"], "kW")
        r2 = by_rule(report, "RES-002")[0]
        self.assertAlmostEqual(r2["actual"], 700.0)
        self.assertAlmostEqual(r2["limit"], 800.0)
        r3 = by_rule(report, "RES-003")[0]
        self.assertAlmostEqual(r3["actual"], 100.0)
        self.assertAlmostEqual(r3["limit"], 150.0)
        self.assertEqual(r3["unit"], "kWh")

    def test_reserve_exact_boundaries_pass(self):
        data = [p1(load_kw=100, grid_buy_kw=100)]
        args = [
            "--capacity-kwh", "1000",
            "--soc-init", "20",
            "--soc-min", "10",
            "--soc-max", "90",
            "--eta-charge", "1",
            "--eta-discharge", "1",
            "--max-charge-kw", "800",
            "--max-discharge-kw", "80",
            "--reserve-discharge-kw", "80",
            "--reserve-charge-kw", "700",
            "--reserve-soc-kwh", "100",
        ]
        code, report, _, _ = self.check_json(data, args, expect_code=0)
        self.assertEqual(report["findings"], [])

    def test_reserve_horizon_scaling(self):
        data = [p1(load_kw=100, grid_buy_kw=100)]
        base = [
            "--capacity-kwh", "1000", "--soc-init", "20", "--eta-charge", "1", "--eta-discharge", "1",
            "--max-discharge-kw", "80", "--reserve-horizon-h", "2",
        ]
        code, report, _, _ = self.check_json(data, base + ["--reserve-discharge-kw", "50"], expect_code=0)
        self.assertEqual(report["findings"], [])
        code, report, _, _ = self.check_json(data, base + ["--reserve-discharge-kw", "51"], expect_code=1)
        self.assertEqual(rule_ids(report), ["RES-001"])
        self.assertAlmostEqual(report["findings"][0]["actual"], 50.0)
        self.assertAlmostEqual(report["findings"][0]["limit"], 51.0)

    def test_reserve_basis_start_vs_end(self):
        data = [p1(load_kw=100, grid_buy_kw=200, battery_charge_kw=100)]
        common = [
            "--capacity-kwh", "1000", "--soc-init", "20", "--soc-min", "10", "--soc-max", "90",
            "--eta-charge", "1", "--eta-discharge", "1", "--max-charge-kw", "1000", "--max-discharge-kw", "1000",
            "--reserve-soc-kwh", "200", "--reserve-discharge-kw", "190",
        ]
        code, report, _, _ = self.check_json(data, common + ["--reserve-basis", "end"], expect_code=0)
        self.assertEqual(report["findings"], [])
        self.assertAlmostEqual(report["summary"]["soc_final_pct"], 30.0, places=6)
        code, report, _, _ = self.check_json(data, common + ["--reserve-basis", "start"], expect_code=1)
        self.assertEqual(sorted(rule_ids(report)), ["RES-001", "RES-003"])
        self.assertAlmostEqual(by_rule(report, "RES-001")[0]["actual"], 100.0)
        self.assertAlmostEqual(by_rule(report, "RES-003")[0]["actual"], 100.0)

    def test_reserve_profile_period_override_json(self):
        data = [
            p1(period=1, load_kw=100, grid_buy_kw=100),
            {"period": 2, "duration_h": 1.0, "load_kw": 100, "grid_buy_kw": 100},
        ]
        profile = self.write_json("reserve.json", [{"period": 2, "reserve_discharge_kw": 450}])
        args = [
            "--capacity-kwh", "1000", "--soc-init", "50", "--soc-min", "10", "--soc-max", "90",
            "--eta-charge", "1", "--eta-discharge", "1", "--max-discharge-kw", "500",
            "--reserve-discharge-kw", "100",
            "--reserve-profile", profile,
        ]
        code, report, _, _ = self.check_json(data, args, expect_code=1)
        self.assertEqual(rule_ids(report), ["RES-001"])
        f = report["findings"][0]
        self.assertEqual(f["period"], 2)
        self.assertAlmostEqual(f["actual"], 400.0)
        self.assertAlmostEqual(f["limit"], 450.0)
        self.assertEqual(report["parameters"]["reserve_profile"], "reserve.json")

    def test_reserve_profile_csv(self):
        data = [p1(load_kw=100, grid_buy_kw=100)]
        profile = self.write_text("reserve.csv", "period,reserve_charge_kw\n1,450\n")
        args = [
            "--capacity-kwh", "1000", "--soc-init", "50", "--soc-min", "10", "--soc-max", "90",
            "--eta-charge", "1", "--eta-discharge", "1", "--max-charge-kw", "600",
            "--reserve-profile", profile,
        ]
        code, report, _, _ = self.check_json(data, args, expect_code=1)
        self.assertEqual(rule_ids(report), ["RES-002"])
        f = report["findings"][0]
        self.assertAlmostEqual(f["actual"], 400.0)
        self.assertAlmostEqual(f["limit"], 450.0)

    def test_reserve_profile_missing_file_exit2(self):
        path = self.write_json("plan.json", [p1(load_kw=100, grid_buy_kw=100)])
        code, _, err = run_cli([path, "--reserve-profile", self.tmpdir / "no-such-profile.json"])
        self.assertEqual(code, 2)
        self.assertIn("输入错误", err)

    def test_reserve_not_evaluated_without_capacity(self):
        data = [p1(load_kw=100, grid_buy_kw=100)]
        code, report, _, _ = self.check_json(data, ["--reserve-discharge-kw", "50"], expect_code=0)
        self.assertEqual(report["findings"], [])
        reserve_ne = [x for x in report["not_evaluated"] if x["check"] == "reserve"]
        self.assertEqual(len(reserve_ne), 1)
        self.assertIn("capacity", reserve_ne[0]["reason"])


class TestTimeAndPeriods(CliTestCase):
    def test_duration_zero_and_negative(self):
        for bad_dt in (0.0, -1.0):
            code, report, _, _ = self.check_json([{"period": 1, "duration_h": bad_dt, "load_kw": 100, "grid_buy_kw": 100}], expect_code=1)
            self.assertEqual(rule_ids(report), ["TIME-001"])
            self.assertEqual(report["findings"][0]["severity"], "error")
            self.assertEqual(report["findings"][0]["field"], "duration_h")

    def test_duration_over_24_warn(self):
        data = [{"period": 1, "duration_h": 30.0, "load_kw": 100, "grid_buy_kw": 100}]
        code, report, _, _ = self.check_json(data, expect_code=0)
        self.assertEqual(rule_ids(report), ["TIME-002"])
        self.assertEqual(report["findings"][0]["severity"], "warn")
        self.assertAlmostEqual(report["findings"][0]["actual"], 30.0)
        self.assertAlmostEqual(report["findings"][0]["limit"], 24.0)
        code, report, _, _ = self.check_json(data, ["--fail-on", "warn"], expect_code=1)
        self.assertEqual(report["verdict"], "fail")

    def test_duration_missing_and_default_dt(self):
        data = [{"period": 1, "load_kw": 100, "grid_buy_kw": 100}]
        code, report, _, _ = self.check_json(data, expect_code=1)
        self.assertEqual(rule_ids(report), ["TIME-001"])
        code, report, _, _ = self.check_json(data, ["--default-dt-h", "0.5"], expect_code=0)
        self.assertEqual(report["findings"], [])
        self.assertAlmostEqual(report["periods"][0]["duration_h"], 0.5)
        self.assertAlmostEqual(report["summary"]["total_load_kwh"], 50.0)

    def test_duration_from_start_end(self):
        data = [{"period": 1, "start": "00:00", "end": "01:30", "load_kw": 100, "grid_buy_kw": 100}]
        code, report, _, _ = self.check_json(data, expect_code=0)
        self.assertEqual(report["findings"], [])
        self.assertAlmostEqual(report["periods"][0]["duration_h"], 1.5)
        self.assertAlmostEqual(report["summary"]["total_load_kwh"], 150.0)
        data2 = [{"period": 1, "start": "23:00", "end": "24:00", "load_kw": 100, "grid_buy_kw": 100}]
        code, report, _, _ = self.check_json(data2, expect_code=0)
        self.assertEqual(report["findings"], [])
        self.assertAlmostEqual(report["periods"][0]["duration_h"], 1.0)

    def test_duration_min_column(self):
        data = [{"period": 1, "duration_min": 30, "load_kw": 100, "grid_buy_kw": 100}]
        code, report, _, _ = self.check_json(data, expect_code=0)
        self.assertAlmostEqual(report["periods"][0]["duration_h"], 0.5)
        self.assertAlmostEqual(report["summary"]["total_load_kwh"], 50.0)

    def test_invalid_start_end_clock(self):
        bad1 = [{"period": 1, "start": "25:00", "end": "01:00", "load_kw": 100, "grid_buy_kw": 100}]
        code, report, _, _ = self.check_json(bad1, expect_code=1)
        self.assertIn("TIME-001", rule_ids(report))
        bad2 = [{"period": 1, "start": "02:00", "end": "01:00", "load_kw": 100, "grid_buy_kw": 100}]
        code, report, _, _ = self.check_json(bad2, expect_code=1)
        self.assertIn("TIME-001", rule_ids(report))

    def test_start_end_vs_duration_mismatch_warn(self):
        data = [{"period": 1, "start": "00:00", "end": "01:00", "duration_h": 2.0, "load_kw": 100, "grid_buy_kw": 100}]
        code, report, _, _ = self.check_json(data, expect_code=0)
        self.assertEqual(rule_ids(report), ["TIME-003"])
        f = report["findings"][0]
        self.assertEqual(f["severity"], "warn")
        self.assertAlmostEqual(f["actual"], 2.0)
        self.assertAlmostEqual(f["limit"], 1.0)
        self.assertAlmostEqual(report["summary"]["total_load_kwh"], 200.0)

    def test_adjacent_period_discontinuity_and_midnight_wrap(self):
        data = [
            {"period": 1, "start": "00:00", "end": "01:00", "duration_h": 1.0, "load_kw": 100, "grid_buy_kw": 100},
            {"period": 2, "start": "01:30", "end": "02:30", "duration_h": 1.0, "load_kw": 100, "grid_buy_kw": 100},
        ]
        code, report, _, _ = self.check_json(data, expect_code=0)
        self.assertEqual(rule_ids(report), ["TIME-003"])
        self.assertEqual(report["findings"][0]["period"], 2)
        wrap = [
            {"period": 1, "start": "23:00", "end": "24:00", "duration_h": 1.0, "load_kw": 100, "grid_buy_kw": 100},
            {"period": 2, "start": "00:00", "end": "01:00", "duration_h": 1.0, "load_kw": 100, "grid_buy_kw": 100},
        ]
        code, report, _, _ = self.check_json(wrap, expect_code=0)
        self.assertEqual(report["findings"], [])

    def test_missing_period(self):
        data = [
            p1(period=1, load_kw=100, grid_buy_kw=100),
            {"period": 2, "duration_h": 1.0, "load_kw": 100, "grid_buy_kw": 100},
            {"period": 4, "duration_h": 1.0, "load_kw": 100, "grid_buy_kw": 100},
        ]
        code, report, _, _ = self.check_json(data, expect_code=1)
        self.assertEqual(rule_ids(report), ["PERIOD-001"])
        f = report["findings"][0]
        self.assertEqual(f["period"], 3)
        self.assertIsNone(f["row"])

    def test_duplicate_period(self):
        data = [
            p1(period=1, load_kw=100, grid_buy_kw=100),
            {"period": 1, "duration_h": 1.0, "load_kw": 100, "grid_buy_kw": 100},
        ]
        code, report, _, _ = self.check_json(data, expect_code=1)
        self.assertIn("PERIOD-002", rule_ids(report))

    def test_out_of_order_period(self):
        data = [
            p1(period=2, load_kw=100, grid_buy_kw=100),
            {"period": 1, "duration_h": 1.0, "load_kw": 100, "grid_buy_kw": 100},
        ]
        code, report, _, _ = self.check_json(data, expect_code=1)
        self.assertIn("PERIOD-003", rule_ids(report))

    def test_invalid_period_value(self):
        data = [{"period": "x", "duration_h": 1.0, "load_kw": 100, "grid_buy_kw": 100}]
        code, report, _, _ = self.check_json(data, expect_code=1)
        self.assertIn("PERIOD-002", rule_ids(report))
        data2 = [{"period": 0, "duration_h": 1.0, "load_kw": 100, "grid_buy_kw": 100}]
        code, report, _, _ = self.check_json(data2, expect_code=1)
        self.assertIn("PERIOD-002", rule_ids(report))

    def test_missing_load_value_csv(self):
        csv_text = (
            "period,duration_h,load_kw,pv_kw,grid_buy_kw\n"
            "1,1.0,100,50,50\n"
            "2,1.0,,50,50\n"
            "3,1.0,abc,50,50\n"
        )
        code, report, _, _ = self.check_csv(csv_text, expect_code=1)
        data_findings = by_rule(report, "DATA-001")
        self.assertEqual(len(data_findings), 2)
        self.assertEqual({f["period"] for f in data_findings}, {2, 3})
        self.assertEqual({f["row"] for f in data_findings}, {3, 4})
        self.assertEqual(data_findings[0]["field"], "load_kw")

    def test_missing_required_column_exit2(self):
        csv_text = "period,duration_h,pv_kw\n1,1.0,50\n"
        code, report, out, err = self.check_csv(csv_text)
        self.assertEqual(code, 2)
        self.assertIn("输入错误", err)
        self.assertEqual(out, "")


class TestCliAndOutputs(CliTestCase):
    def test_json_structure(self):
        data = [p1(load_kw=100, pv_kw=80)]
        code, report, _, _ = self.check_json(data, expect_code=1)
        for key in (
            "tool", "version", "generated_at", "input", "parameters", "summary", "findings",
            "events", "periods", "not_evaluated", "assumptions", "disclaimer", "fail_on", "failed", "verdict",
        ):
            self.assertIn(key, report)
        self.assertEqual(report["tool"], "microgrid-dispatch-check")
        self.assertEqual(report["version"], "1.0.0")
        self.assertEqual(report["input"]["format"], "json")
        self.assertEqual(report["input"]["file"], "plan.json")
        for key in (
            "period_count", "violation_count", "error_count", "warn_count", "info_count", "max_severity",
            "rule_counts", "total_load_kwh", "total_curtailment_kwh", "total_load_shed_kwh",
            "soc_final_pct", "max_abs_balance_residual_kw",
        ):
            self.assertIn(key, report["summary"])
        f = report["findings"][0]
        for key in ("rule_id", "severity", "period", "row", "field", "message", "actual", "limit", "unit", "suggestion"):
            self.assertIn(key, f)
        self.assertEqual(f["rule_id"], "BAL-001")
        self.assertEqual(f["severity"], "error")
        self.assertEqual(f["row"], 1)
        self.assertTrue(f["unit"])
        self.assertTrue(f["suggestion"])
        self.assertIsInstance(report["assumptions"], list)
        self.assertGreaterEqual(len(report["assumptions"]), 5)
        self.assertIn("不替代 EMS", report["disclaimer"])
        # 报告里不应出现本机绝对路径
        self.assertNotIn(str(self.tmpdir), json.dumps(report, ensure_ascii=False))

    def test_out_json_and_out_md_written_with_quiet(self):
        path = self.write_json("plan.json", [p1(load_kw=100, pv_kw=80)])
        out_json = self.tmpdir / "reports" / "report.json"
        out_md = self.tmpdir / "reports" / "report.md"
        code, out, err = run_cli([path, "--quiet", "--out-json", out_json, "--out-md", out_md])
        self.assertEqual(code, 1, msg=err)
        self.assertEqual(out, "")
        self.assertTrue(out_json.is_file())
        self.assertTrue(out_md.is_file())
        report = json.loads(out_json.read_text(encoding="utf-8"))
        self.assertEqual(report["findings"][0]["rule_id"], "BAL-001")
        md = out_md.read_text(encoding="utf-8")
        for token in (
            "# 微电网/储能调度方案核查报告",
            "## 关键统计",
            "## 违规明细",
            "## 逐时段结果",
            "## 口径与假设",
            "BAL-001",
            "不通过",
            "微电网/储能调度方案核查",
        ):
            self.assertIn(token, md)
        self.assertNotIn(str(self.tmpdir), md)

    def test_default_markdown_stdout(self):
        path = self.write_json("plan.json", {"periods": VALID_PERIODS})
        code, out, err = run_cli([path] + VALID_ARGS)
        self.assertEqual(code, 0, msg=err)
        self.assertTrue(out.startswith("# 微电网/储能调度方案核查报告"))
        self.assertIn("结论：**通过**", out)
        self.assertIn("无违规或告警项", out)
        # 报告参数为完整口径列表时没有未评估项
        self.assertNotIn("## 未评估项", out)

    def test_fail_on_thresholds(self):
        data = [p1(load_kw=100, pv_kw=50, curtail_kw=80, grid_buy_kw=130)]  # 仅 CURT-002 warn
        code, report, _, _ = self.check_json(data, expect_code=0)
        self.assertEqual(report["fail_on"], "error")
        self.assertEqual(report["verdict"], "pass")
        self.assertFalse(report["failed"])
        code, report, _, _ = self.check_json(data, ["--fail-on", "warn"], expect_code=1)
        self.assertEqual(report["verdict"], "fail")
        self.assertTrue(report["failed"])
        code, report, _, _ = self.check_json(data, ["--fail-on", "info"], expect_code=1)
        code, report, _, _ = self.check_json(data, ["--fail-on", "never"], expect_code=0)
        self.assertEqual(report["verdict"], "pass")
        # 有 error 时 --fail-on never 仍返回 0
        err_data = [p1(load_kw=100, pv_kw=80)]
        code, report, _, _ = self.check_json(err_data, ["--fail-on", "never"], expect_code=0)
        self.assertEqual(report["summary"]["error_count"], 1)
        self.assertEqual(report["verdict"], "pass")

    def test_quiet_suppresses_stdout_keeps_code(self):
        path = self.write_json("plan.json", [p1(load_kw=100, pv_kw=80)])
        code, out, err = run_cli([path, "--quiet"])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")

    def test_json_flag_with_violations(self):
        data = [p1(load_kw=100, pv_kw=80)]
        code, report, out, _ = self.check_json(data, expect_code=1)
        self.assertTrue(out.lstrip().startswith("{"))
        self.assertEqual(report["summary"]["violation_count"], 1)

    def test_help_and_version(self):
        code, out, err = run_cli(["--help"])
        self.assertEqual(code, 0)
        self.assertIn("微电网/储能调度方案约束核查", out)
        self.assertIn("--capacity-kwh", out)
        code, out, err = run_cli(["--version"])
        self.assertEqual(code, 0)
        self.assertIn("microgrid-dispatch-check 1.0.0", out)

    def test_input_errors_exit2(self):
        code, out, err = run_cli([self.tmpdir / "missing.json"])
        self.assertEqual(code, 2)
        self.assertIn("输入错误", err)
        bad_json = self.write_text("bad.json", "{not json")
        code, out, err = run_cli([bad_json])
        self.assertEqual(code, 2)
        self.assertIn("输入错误", err)
        wrong_shape = self.write_text("wrong.json", '{"periods": "nope"}')
        code, out, err = run_cli([wrong_shape])
        self.assertEqual(code, 2)
        self.assertIn("输入错误", err)
        empty_csv = self.write_text("empty.csv", "")
        code, out, err = run_cli([empty_csv])
        self.assertEqual(code, 2)
        self.assertIn("输入错误", err)
        no_records = self.write_json("empty.json", {"periods": []})
        code, out, err = run_cli([no_records])
        self.assertEqual(code, 2)
        self.assertIn("输入错误", err)

    def test_argument_errors_exit2(self):
        path = self.write_json("plan.json", [p1(load_kw=100, grid_buy_kw=100)])
        cases = [
            ["--capacity-kwh", "0"],
            ["--capacity-kwh", "-5"],
            ["--eta-charge", "1.5"],
            ["--eta-discharge", "0"],
            ["--soc-min", "90", "--soc-max", "10"],
            ["--soc-max", "101"],
            ["--soc-init", "120"],
            ["--reserve-horizon-h", "0"],
            ["--max-charge-kw", "-1"],
            ["--balance-tol-kw", "-0.1"],
            ["--grid-import-limit-kw", "-5"],
            ["--reserve-soc-kwh", "-1"],
        ]
        for extra in cases:
            code, out, err = run_cli([path] + extra)
            self.assertEqual(code, 2, msg=f"extra={extra} err={err!r}")
            self.assertIn("参数错误", err, msg=f"extra={extra}")
        code, out, err = run_cli([])
        self.assertEqual(code, 2)
        self.assertIn("参数错误", err)

    def test_input_optional_flag(self):
        path = self.write_json("plan.json", [p1(load_kw=100, grid_buy_kw=100)])
        code, out, err = run_cli(["--input", path, "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["findings"], [])

    def test_format_override(self):
        path = self.write_text("plan.dat", json.dumps({"periods": [p1(load_kw=100, grid_buy_kw=100)]}))
        code, out, err = run_cli([path, "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["input"]["format"], "json")
        code, out, err = run_cli([path, "--json", "--format", "csv"])
        self.assertEqual(code, 2)
        self.assertIn("输入错误", err)


if __name__ == "__main__":
    unittest.main()
