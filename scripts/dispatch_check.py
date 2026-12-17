#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""microgrid-dispatch-check: 微电网/储能调度方案约束核查（纯 Python 标准库）。

输入：调度计划 CSV 或 JSON（逐时段：时长、负荷、光伏/风电、电网购售电、储能充放电、
可选 SOC、柴油/其他电源、弃电/切负荷）。
输出：违规清单、逐时段递推结果、汇总统计；Markdown / JSON 报告与退出码。

口径与规则详见 references/formulas.md 与 references/rules.md。
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

TOOL_NAME = "microgrid-dispatch-check"
TOOL_VERSION = "1.0.0"

EPS = 1e-6          # 通用数值容差（kW / 百分比点）
SOC_EPS = 1e-6      # SOC 百分比点容差
REL_EPS = 1e-9      # 相对容差，用于上限/备用边界避免浮点误报

POWER_FIELDS = [
    "pv_kw",
    "wind_kw",
    "diesel_kw",
    "other_kw",
    "grid_buy_kw",
    "grid_sell_kw",
    "battery_charge_kw",
    "battery_discharge_kw",
    "curtail_kw",
    "load_shed_kw",
]

CANONICAL_FIELDS = ["period", "start", "end", "duration_h", "duration_min", "load_kw", "soc_pct", "soc"] + POWER_FIELDS

SEVERITY_ORDER = {"info": 1, "warn": 2, "error": 3}
FAIL_ON_CHOICES = ("error", "warn", "info", "never")
EFF_MODE_CHOICES = ("both", "charge", "discharge", "none")
RESERVE_BASIS_CHOICES = ("end", "start")


def enable_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                pass


def r6(x: Optional[float]) -> Optional[float]:
    if x is None:
        return None
    v = round(float(x), 6)
    if v == 0.0:
        return 0.0
    return v


def fmt_num(x: Optional[float], digits: int = 3) -> str:
    if x is None:
        return "-"
    if isinstance(x, bool):
        return "true" if x else "false"
    if isinstance(x, (int, float)):
        return f"{x:.{digits}f}".rstrip("0").rstrip(".") if x != int(x) else str(int(x))
    return str(x)


class InputError(Exception):
    """输入或参数错误（退出码 2）。"""


# ---------------------------------------------------------------------------
# 规则表
# ---------------------------------------------------------------------------
RULES: Dict[str, Dict[str, str]] = {
    "DATA-001": {
        "severity": "error",
        "title": "字段缺失或非数值",
        "suggestion": "补齐该时段缺失字段，确保数值有限（非 NaN/Inf）；必需字段为 load_kw 与时长。",
    },
    "TIME-001": {
        "severity": "error",
        "title": "时长非法或无法确定",
        "suggestion": "给出正的 duration_h / duration_min，或同时给出 start 与 end（HH:MM，允许 24:00），或传 --default-dt-h。",
    },
    "TIME-002": {
        "severity": "warn",
        "title": "单时段时长超过 24 小时",
        "suggestion": "确认时长单位是否为小时（分钟请用 duration_min）；若为多日聚合时段请在说明中注明并确认可接受。",
    },
    "TIME-003": {
        "severity": "warn",
        "title": "起止时间与时长不一致或相邻时段不连续",
        "suggestion": "核对 start/end 与 duration_h/duration_min；若计划本就跨时段或允许缺口，请在方案说明中注明。",
    },
    "PERIOD-001": {
        "severity": "error",
        "title": "缺时段",
        "suggestion": "补齐缺失编号的时段，或修正 period 编号使其从 1 起连续（1..N）。",
    },
    "PERIOD-002": {
        "severity": "error",
        "title": "时段号重复或非法",
        "suggestion": "period 必须是从 1 开始的连续正整数且不得重复。",
    },
    "PERIOD-003": {
        "severity": "error",
        "title": "时段号未按递增顺序排列",
        "suggestion": "按 period 递增顺序排列各时段（输入顺序即时间顺序）。",
    },
    "NEG-001": {
        "severity": "error",
        "title": "负荷为负",
        "suggestion": "负荷应为非负值；若表示倒送请改用 grid_sell_kw 或储能充电字段。",
    },
    "NEG-002": {
        "severity": "error",
        "title": "功率字段为负",
        "suggestion": "电源、电网购售电、储能充放电功率均应为非负值；方向请用对应的成对字段表示。",
    },
    "CURT-001": {
        "severity": "error",
        "title": "弃电功率为负",
        "suggestion": "curtail_kw 应为非负值（弃光/弃风量）。",
    },
    "CURT-002": {
        "severity": "warn",
        "title": "弃电量超过可用可再生能源",
        "suggestion": "弃电不应超过当期光伏+风电可发功率；核对 curtail_kw 是否误填为总发电量或单位不一致。",
    },
    "SHED-001": {
        "severity": "error",
        "title": "切负荷功率为负",
        "suggestion": "load_shed_kw 应为非负值（被切除的负荷量）。",
    },
    "SHED-002": {
        "severity": "warn",
        "title": "切负荷量超过负荷",
        "suggestion": "切负荷不应超过当期负荷；核对 load_shed_kw 的统计口径（是否误填为剩余负荷）。",
    },
    "BAL-001": {
        "severity": "error",
        "title": "功率平衡残差超容差",
        "suggestion": "按 供给(可再生+柴油/其他+购电+放电) = 需求(负荷−切负荷+售电+充电+弃电) 配平；检查漏项、符号或单位（MW/kW）。",
    },
    "BATT-001": {
        "severity": "error",
        "title": "充电功率超过上限",
        "suggestion": "降低 battery_charge_kw 或调整其他电源/负荷，使其不超过最大充电功率；同时复核时长对应的能量不越 SOC 上限。",
    },
    "BATT-002": {
        "severity": "error",
        "title": "放电功率超过上限",
        "suggestion": "降低 battery_discharge_kw 或增配其他电源/购电，使其不超过最大放电功率。",
    },
    "BATT-003": {
        "severity": "error",
        "title": "储能同时充电与放电",
        "suggestion": "同一时段只保留充电或放电之一（净功率口径）；若模型确实允许同时充放（如调频叠加），显式加 --allow-simultaneous-charge-discharge。",
    },
    "SOC-001": {
        "severity": "error",
        "title": "SOC 超过上限",
        "suggestion": "减少充电功率、增加放电或缩短充电时长，使时段末 SOC 不超过 soc_max；核对容量与效率口径。",
    },
    "SOC-002": {
        "severity": "error",
        "title": "SOC 低于下限",
        "suggestion": "减少放电功率、增加充电或购电，使时段末 SOC 不低于 soc_min。",
    },
    "SOC-003": {
        "severity": "error",
        "title": "初始 SOC 超出运行上下限",
        "suggestion": "将 --soc-init 调到 [soc_min, soc_max] 区间内，或说明初始状态是否允许越限。",
    },
    "SOC-004": {
        "severity": "error",
        "title": "SOC 回显与递推结果不一致（能量守恒校验失败）",
        "suggestion": "核对输入的 SOC 列、容量 C、充放电效率与时长；确认 SOC 为时段末值口径、效率是否双侧计入。",
    },
    "SOC-005": {
        "severity": "error",
        "title": "末时段 SOC 不满足目标值",
        "suggestion": "调整末段充放电或全计划能量安排，使最终 SOC 落在 --soc-end ± --soc-end-tol 内。",
    },
    "SOC-006": {
        "severity": "error",
        "title": "循环调度期末 SOC 未回到初值",
        "suggestion": "按 --cyclic 要求调整全周期充放电总量，使末时段 SOC 回到初始 SOC（默认容差 --soc-end-tol）。",
    },
    "GRID-001": {
        "severity": "error",
        "title": "购电功率超过电网交换上限",
        "suggestion": "降低 grid_buy_kw（增配本地电源/放电）或核对 --grid-import-limit-kw 是否按接入容量正确设置。",
    },
    "GRID-002": {
        "severity": "error",
        "title": "售电功率超过电网交换上限",
        "suggestion": "降低 grid_sell_kw（增加充电/负荷或弃电）或核对 --grid-export-limit-kw。",
    },
    "GRID-003": {
        "severity": "error",
        "title": "电网同时购电与售电",
        "suggestion": "同一时段只保留购电或售电之一（净交换口径）。",
    },
    "RES-001": {
        "severity": "error",
        "title": "放电备用容量不足",
        "suggestion": "提高期末 SOC、放宽 SOC 下限或提高功率上限，或降低 --reserve-discharge-kw / 时段备用要求。",
    },
    "RES-002": {
        "severity": "error",
        "title": "充电备用容量不足",
        "suggestion": "降低期末 SOC（留出充电空间）、提高 SOC 上限或充电功率上限，或降低 --reserve-charge-kw 要求。",
    },
    "RES-003": {
        "severity": "error",
        "title": "SOC 能量储备不足",
        "suggestion": "提高期末 SOC 或容量，或降低 --reserve-soc-kwh 要求；注意 --reserve-basis 选择期末还是期初口径。",
    },
}

RULE_ORDER = {rid: idx for idx, rid in enumerate(RULES.keys())}


# ---------------------------------------------------------------------------
# 解析工具
# ---------------------------------------------------------------------------
def to_float(value: Any) -> Tuple[Optional[float], Optional[str]]:
    """把输入值转成有限 float；失败返回 (None, 原因)。"""
    if value is None:
        return None, "空值"
    if isinstance(value, bool):
        return None, "布尔值不是数值"
    if isinstance(value, (int, float)):
        v = float(value)
        if not math.isfinite(v):
            return None, "非有限数值"
        return v, None
    if isinstance(value, str):
        s = value.strip()
        if s == "":
            return None, "空值"
        try:
            v = float(s)
        except ValueError:
            return None, f"无法解析为数值: {value!r}"
        if not math.isfinite(v):
            return None, "非有限数值"
        return v, None
    return None, f"类型不支持: {type(value).__name__}"


HMS_RE = re.compile(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$")


def parse_clock(value: Any) -> Tuple[Optional[int], Optional[str]]:
    """把 HH:MM[:SS] 解析为当日分钟数（允许 24:00 = 1440）。"""
    if value is None:
        return None, None
    if not isinstance(value, str):
        return None, "时间不是字符串"
    s = value.strip()
    if s == "":
        return None, None
    m = HMS_RE.match(s)
    if not m:
        return None, f"时间格式应为 HH:MM: {s!r}"
    hh, mm, ss = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
    if hh == 24 and mm == 0 and ss == 0:
        return 1440, None
    if not (0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 59):
        return None, f"时间越界: {s!r}"
    return hh * 60 + mm + ss / 60.0, None


# ---------------------------------------------------------------------------
# 输入读取
# ---------------------------------------------------------------------------
def _norm_key(key: str) -> str:
    return str(key).strip().lower()


def _records_from_rows(rows: List[Tuple[int, Dict[str, Any]]]) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    for idx, (row_no, raw) in enumerate(rows, 1):
        norm: Dict[str, Any] = {}
        for k, v in raw.items():
            if k is None:
                continue
            norm[_norm_key(k)] = v
        period_raw = norm.get("period")
        declared: Optional[int] = None
        period_issue: Optional[Tuple[str, Any, str]] = None
        if period_raw is None or (isinstance(period_raw, str) and period_raw.strip() == ""):
            declared = idx
        else:
            val, err = to_float(period_raw)
            if err is not None:
                period_issue = ("PERIOD-002", period_raw, "时段号无法解析为整数")
            elif abs(val - round(val)) > 1e-9 or round(val) < 1:
                period_issue = ("PERIOD-002", period_raw, "时段号必须为正整数")
            else:
                declared = int(round(val))
        records.append(
            {
                "index": idx,
                "row": row_no,
                "period": declared if declared is not None else idx,
                "period_declared": declared,
                "period_issue": period_issue,
                "raw": norm,
            }
        )
    return records


def _csv_records(text: str) -> List[Dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise InputError("CSV 为空或缺少表头行")
    headers = [_norm_key(h) for h in reader.fieldnames if h is not None]
    if "load_kw" not in headers:
        raise InputError("CSV 缺少必需列 load_kw（列名见 references/dispatch-plan-template.md）")
    rows: List[Tuple[int, Dict[str, Any]]] = []
    for i, row in enumerate(reader):
        if row is None:
            continue
        values = [v for v in row.values() if v is not None and str(v).strip() != ""]
        if not values:
            continue
        raw = dict(row)
        raw["__line__"] = reader.line_num
        rows.append((reader.line_num, raw))
    out: List[Dict[str, Any]] = []
    for item in _records_from_rows(rows):
        item["row"] = item["raw"].pop("__line__", item["row"])
        out.append(item)
    return out


def _json_records(text: str) -> List[Dict[str, Any]]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"JSON 解析失败：第 {exc.lineno} 行第 {exc.colno} 列 {exc.msg}") from exc
    if isinstance(data, dict):
        periods = data.get("periods")
        if periods is None:
            raise InputError("JSON 缺少 periods 数组")
    elif isinstance(data, list):
        periods = data
    else:
        raise InputError("JSON 顶层必须是对象（含 periods 数组）或数组")
    if not isinstance(periods, list):
        raise InputError("periods 必须是数组")
    rows: List[Tuple[int, Dict[str, Any]]] = []
    for i, item in enumerate(periods, 1):
        if not isinstance(item, dict):
            raise InputError(f"periods 第 {i} 项不是对象")
        rows.append((i, item))
    return _records_from_rows(rows)


def load_plan(path: Path, fmt: Optional[str]) -> Tuple[str, List[Dict[str, Any]]]:
    if not path.is_file():
        raise InputError(f"输入文件不存在：{path.name}")
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise InputError(f"无法读取输入文件：{exc.__class__.__name__}") from exc
    if fmt is None:
        suffix = path.suffix.lower()
        if suffix == ".json":
            fmt = "json"
        elif suffix in (".csv", ".txt", ".tsv"):
            fmt = "csv"
        else:
            stripped = text.lstrip()
            fmt = "json" if stripped.startswith(("{", "[")) else "csv"
    if fmt == "json":
        records = _json_records(text)
    else:
        records = _csv_records(text)
    if not records:
        raise InputError("输入文件没有任何时段记录")
    return fmt, records


def load_reserve_profile(path: Path) -> Dict[int, Dict[str, float]]:
    if not path.is_file():
        raise InputError(f"备用配置文件不存在：{path.name}")
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise InputError(f"无法读取备用配置文件：{exc.__class__.__name__}") from exc
    raw_items: List[Tuple[Any, Any]] = []
    suffix = path.suffix.lower()
    is_json = suffix == ".json" or text.lstrip().startswith(("{", "["))
    if is_json:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise InputError(f"备用配置 JSON 解析失败：第 {exc.lineno} 行 {exc.msg}") from exc
        if isinstance(data, dict):
            data = data.get("periods", data.get("profile", data))
        if isinstance(data, dict):
            expanded: List[Any] = []
            for k, v in data.items():
                if not isinstance(v, dict):
                    raise InputError("备用配置按 period 键映射时，每项必须是对象")
                item = dict(v)
                item.setdefault("period", k)
                expanded.append(item)
            data = expanded
        if not isinstance(data, list):
            raise InputError("备用配置 JSON 应为数组或含 periods/profile 数组的对象")
        for item in data:
            if not isinstance(item, dict):
                raise InputError("备用配置数组项必须是对象")
            raw_items.append((item.get("period"), item))
    else:
        reader = csv.DictReader(io.StringIO(text))
        if reader.fieldnames is None or "period" not in [_norm_key(h) for h in reader.fieldnames if h]:
            raise InputError("备用配置 CSV 缺少表头或 period 列")
        for row in reader:
            norm = {_norm_key(k): v for k, v in row.items() if k is not None}
            if not any(str(v).strip() for v in norm.values() if v is not None):
                continue
            raw_items.append((norm.get("period"), norm))
    profile: Dict[int, Dict[str, float]] = {}
    keys = ("reserve_discharge_kw", "reserve_charge_kw", "reserve_soc_kwh")
    for period_raw, item in raw_items:
        pv, err = to_float(period_raw)
        if err is not None or abs(pv - round(pv)) > 1e-9 or round(pv) < 1:
            raise InputError(f"备用配置中的 period 非法：{period_raw!r}")
        period = int(round(pv))
        norm_item = {_norm_key(k): v for k, v in item.items()}
        req: Dict[str, float] = {}
        for key in keys:
            if key in norm_item and norm_item[key] is not None and not (isinstance(norm_item[key], str) and norm_item[key].strip() == ""):
                val, verr = to_float(norm_item[key])
                if verr is not None:
                    raise InputError(f"备用配置第 {period} 时段 {key} 非数值：{verr}")
                if val < 0:
                    raise InputError(f"备用配置第 {period} 时段 {key} 不能为负")
                req[key] = val
        profile[period] = req
    return profile


# ---------------------------------------------------------------------------
# 核查核心
# ---------------------------------------------------------------------------
def check_plan(
    records: List[Dict[str, Any]],
    params: Dict[str, Any],
    reserve_profile: Optional[Dict[int, Dict[str, float]]] = None,
    input_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    findings: List[Dict[str, Any]] = []
    not_evaluated: List[Dict[str, str]] = []
    events: List[Dict[str, Any]] = []

    cap = params["capacity_kwh"]
    soc_min = params["soc_min_pct"]
    soc_max = params["soc_max_pct"]
    soc_init = params["soc_init_pct"]
    soc_end_target = params["soc_end_pct"]
    soc_end_tol = params["soc_end_tol_pp"]
    cyclic = params["cyclic"]
    cyclic_tol = params["cyclic_tol_pp"]
    max_ch = params["max_charge_kw"]
    max_dis = params["max_discharge_kw"]
    eta_c = params["eta_charge"]
    eta_d = params["eta_discharge"]
    eff_mode = params["eff_mode"]
    g_imp = params["grid_import_limit_kw"]
    g_exp = params["grid_export_limit_kw"]
    allow_sim = params["allow_simultaneous_charge_discharge"]
    bal_tol = params["balance_tol_kw"]
    bal_rel = params["balance_tol_rel"]
    soc_tol = params["soc_tol_pp"]
    res_dis_req_global = params["reserve_discharge_kw"]
    res_ch_req_global = params["reserve_charge_kw"]
    res_soc_req_global = params["reserve_soc_kwh"]
    horizon = params["reserve_horizon_h"]
    res_basis = params["reserve_basis"]
    default_dt = params["default_dt_h"]
    profile = reserve_profile or {}

    def add(
        rule_id: str,
        period: Optional[int],
        row: Optional[int],
        message: str,
        actual: Any = None,
        limit: Any = None,
        unit: str = "",
        field: str = "",
    ) -> None:
        rule = RULES[rule_id]
        findings.append(
            {
                "rule_id": rule_id,
                "severity": rule["severity"],
                "period": period,
                "row": row,
                "field": field,
                "message": message,
                "actual": r6(actual) if isinstance(actual, float) else actual,
                "limit": r6(limit) if isinstance(limit, float) else limit,
                "unit": unit,
                "suggestion": rule["suggestion"],
            }
        )

    # ---- 时段编号检查 ----
    declared_periods: List[Optional[int]] = []
    for rec in records:
        if rec["period_issue"] is not None:
            rule_id, actual_raw, msg = rec["period_issue"]
            add(rule_id, rec["index"], rec["row"], f"第 {rec['row']} 行：{msg}", actual=actual_raw, field="period")
            declared_periods.append(None)
        else:
            declared_periods.append(rec["period_declared"])
    valid_p = [p for p in declared_periods if p is not None]
    seen: set = set()
    prev_p: Optional[int] = None
    for rec, p in zip(records, declared_periods):
        if p is None:
            prev_p = None
            continue
        if p in seen:
            add("PERIOD-002", p, rec["row"], f"时段号 {p} 重复出现", actual=p, field="period")
        elif prev_p is not None and p < prev_p:
            add("PERIOD-003", p, rec["row"], f"时段号未递增：{p} 出现在 {prev_p} 之后", actual=p, limit=prev_p, field="period")
        seen.add(p)
        prev_p = p if prev_p is None or p > prev_p else prev_p
    if valid_p:
        max_p = max(valid_p)
        missing = sorted(set(range(1, max_p + 1)) - set(valid_p))
        for mp in missing:
            add("PERIOD-001", mp, None, f"缺少时段 {mp}（已有时段 1..{max_p} 中未找到）", actual=mp, limit="1..N 连续", field="period")

    # ---- 逐时段解析与检查 ----
    period_out: List[Dict[str, Any]] = []
    residual_to_check: List[Tuple[int, int, float, float]] = []
    cur_soc: Optional[float] = None
    chain_ok = cap is not None and soc_init is not None
    if soc_init is not None and (soc_init < soc_min - SOC_EPS or soc_init > soc_max + SOC_EPS):
        add(
            "SOC-003",
            0,
            None,
            f"初始 SOC {fmt_num(soc_init)}% 不在运行区间 [{fmt_num(soc_min)}%, {fmt_num(soc_max)}%] 内",
            actual=soc_init,
            limit=[soc_min, soc_max],
            unit="%",
            field="soc_init_pct",
        )
    if chain_ok:
        cur_soc = float(soc_init)

    prev_end_clock: Optional[float] = None
    totals = {
        "load": 0.0,
        "served_load": 0.0,
        "pv": 0.0,
        "wind": 0.0,
        "diesel": 0.0,
        "other": 0.0,
        "grid_buy": 0.0,
        "grid_sell": 0.0,
        "charge": 0.0,
        "discharge": 0.0,
        "curtail": 0.0,
        "load_shed": 0.0,
    }
    peaks = {
        "load_kw": 0.0,
        "grid_import_kw": 0.0,
        "grid_export_kw": 0.0,
        "charge_kw": 0.0,
        "discharge_kw": 0.0,
        "abs_balance_residual_kw": 0.0,
    }
    soc_values: List[float] = []
    if soc_init is not None:
        soc_values.append(float(soc_init))
    checked_rows = 0
    energy_rows = 0

    for rec in records:
        row = rec["row"]
        period = rec["period"]
        raw = rec["raw"]
        rec_invalid = False

        # 时长解析
        start_str = raw.get("start")
        end_str = raw.get("end")
        start_min, s_err = parse_clock(start_str)
        end_min, e_err = parse_clock(end_str)
        clock_ok = True
        if s_err:
            add("TIME-001", period, row, f"start 时间非法：{s_err}", actual=start_str, field="start")
            clock_ok = False
        if e_err:
            add("TIME-001", period, row, f"end 时间非法：{e_err}", actual=end_str, field="end")
            clock_ok = False
        clock_span: Optional[float] = None
        if start_min is not None and end_min is not None:
            if end_min <= start_min:
                add(
                    "TIME-001",
                    period,
                    row,
                    f"结束时间必须晚于开始时间：start={start_str} end={end_str}",
                    actual=end_str,
                    limit=start_str,
                    field="end",
                )
                clock_ok = False
                prev_end_clock = None
            else:
                clock_span = (end_min - start_min) / 60.0
                if prev_end_clock is not None and not (abs(prev_end_clock - 1440) < 1e-9 and abs(start_min) < 1e-9):
                    if abs(prev_end_clock - start_min) > 1e-6:
                        add(
                            "TIME-003",
                            period,
                            row,
                            f"相邻时段不连续：上一时段结束 {fmt_num(prev_end_clock, 2)} 分，本时段开始 {fmt_num(start_min, 2)} 分",
                            actual=start_min,
                            limit=prev_end_clock,
                            unit="min",
                            field="start",
                        )
                prev_end_clock = end_min
        elif start_min is not None or end_min is not None:
            prev_end_clock = None

        dt: Optional[float] = None
        dt_err: Optional[str] = None
        dur_raw = raw.get("duration_h")
        dur_min_raw = raw.get("duration_min")
        if dur_raw is not None and not (isinstance(dur_raw, str) and dur_raw.strip() == ""):
            val, err = to_float(dur_raw)
            if err is not None:
                add("TIME-001", period, row, f"duration_h 非法：{err}", actual=dur_raw, field="duration_h")
                dt_err = f"duration_h 非法：{err}"
            else:
                dt = val
        elif dur_min_raw is not None and not (isinstance(dur_min_raw, str) and dur_min_raw.strip() == ""):
            val, err = to_float(dur_min_raw)
            if err is not None:
                add("TIME-001", period, row, f"duration_min 非法：{err}", actual=dur_min_raw, field="duration_min")
                dt_err = f"duration_min 非法：{err}"
            else:
                dt = val / 60.0
        elif clock_span is not None:
            dt = clock_span
        elif default_dt is not None:
            dt = default_dt
        else:
            add(
                "TIME-001",
                period,
                row,
                "无法确定时段时长：缺少 duration_h/duration_min、start+end，且未提供 --default-dt-h",
                field="duration_h",
            )
            dt_err = "时长缺失"

        if dt is not None:
            if dt <= 0:
                add("TIME-001", period, row, f"时长必须为正：{fmt_num(dt, 6)} h", actual=dt, limit="> 0", unit="h", field="duration_h")
                dt_err = "时长非正"
                dt = None
            elif dt > 24 + 1e-9:
                add("TIME-002", period, row, f"单时段时长 {fmt_num(dt, 6)} h 超过 24 h", actual=dt, limit=24.0, unit="h", field="duration_h")
            if dt is not None and clock_ok and clock_span is not None and abs(dt - clock_span) > 1e-6:
                add(
                    "TIME-003",
                    period,
                    row,
                    f"duration_h={fmt_num(dt, 6)} 与 start/end 推算时长 {fmt_num(clock_span, 6)} h 不一致",
                    actual=dt,
                    limit=clock_span,
                    unit="h",
                    field="duration_h",
                )

        # 必需数值：负荷
        load_val, load_err = to_float(raw.get("load_kw"))
        if load_err is not None:
            add("DATA-001", period, row, f"load_kw 缺失或非法：{load_err}", actual=raw.get("load_kw"), field="load_kw")
            rec_invalid = True

        # 可选功率字段
        vals: Dict[str, float] = {}
        for f in POWER_FIELDS:
            if f not in raw or raw.get(f) is None or (isinstance(raw.get(f), str) and raw.get(f).strip() == ""):
                vals[f] = 0.0
                continue
            val, err = to_float(raw.get(f))
            if err is not None:
                add("DATA-001", period, row, f"{f} 非法：{err}", actual=raw.get(f), field=f)
                rec_invalid = True
                vals[f] = 0.0
            else:
                vals[f] = val

        # 声明 SOC（可选）
        declared_soc: Optional[float] = None
        soc_raw = raw.get("soc_pct")
        if soc_raw is None or (isinstance(soc_raw, str) and soc_raw.strip() == ""):
            soc_raw = raw.get("soc")
        if soc_raw is not None and not (isinstance(soc_raw, str) and soc_raw.strip() == ""):
            val, err = to_float(soc_raw)
            if err is not None:
                add("DATA-001", period, row, f"soc_pct 非法：{err}", actual=soc_raw, field="soc_pct")
                rec_invalid = True
            elif val < 0 or val > 100:
                add("SOC-001" if val > 100 else "SOC-002", period, row, f"声明 SOC {fmt_num(val)}% 超出物理范围 0–100%", actual=val, limit=[0.0, 100.0], unit="%", field="soc_pct")
                declared_soc = val
            else:
                declared_soc = val

        soc_start_val: Optional[float] = None
        soc_end_val: Optional[float] = None
        residual: Optional[float] = None
        balance_ok: Optional[bool] = None

        if not rec_invalid:
            checked_rows += 1
            load_kw = load_val if load_val is not None else 0.0
            pv = vals["pv_kw"]
            wind = vals["wind_kw"]
            diesel = vals["diesel_kw"]
            other = vals["other_kw"]
            gb = vals["grid_buy_kw"]
            gs = vals["grid_sell_kw"]
            ch = vals["battery_charge_kw"]
            dis = vals["battery_discharge_kw"]
            curtail = vals["curtail_kw"]
            shed = vals["load_shed_kw"]

            # 负值检查
            if load_kw < -EPS:
                add("NEG-001", period, row, f"负荷为负：{fmt_num(load_kw)} kW", actual=load_kw, limit=0.0, unit="kW", field="load_kw")
            for f in ("pv_kw", "wind_kw", "diesel_kw", "other_kw", "grid_buy_kw", "grid_sell_kw", "battery_charge_kw", "battery_discharge_kw"):
                if vals[f] < -EPS:
                    add("NEG-002", period, row, f"{f} 为负：{fmt_num(vals[f])} kW", actual=vals[f], limit=0.0, unit="kW", field=f)
            if curtail < -EPS:
                add("CURT-001", period, row, f"弃电功率为负：{fmt_num(curtail)} kW", actual=curtail, limit=0.0, unit="kW", field="curtail_kw")
            if shed < -EPS:
                add("SHED-001", period, row, f"切负荷功率为负：{fmt_num(shed)} kW", actual=shed, limit=0.0, unit="kW", field="load_shed_kw")
            if curtail > EPS and curtail > pv + wind + EPS:
                add(
                    "CURT-002",
                    period,
                    row,
                    f"弃电 {fmt_num(curtail)} kW 超过当期光伏+风电可发 {fmt_num(pv + wind)} kW",
                    actual=curtail,
                    limit=pv + wind,
                    unit="kW",
                    field="curtail_kw",
                )
            if shed > load_kw + EPS:
                add(
                    "SHED-002",
                    period,
                    row,
                    f"切负荷 {fmt_num(shed)} kW 超过当期负荷 {fmt_num(load_kw)} kW",
                    actual=shed,
                    limit=load_kw,
                    unit="kW",
                    field="load_shed_kw",
                )

            # 功率平衡
            supply = pv + wind + diesel + other + gb + dis
            demand = (load_kw - shed) + gs + ch + curtail
            residual = supply - demand
            scale = max(abs(supply), abs(demand), 1e-9)
            tol_eff = max(bal_tol, bal_rel * scale)
            balance_ok = abs(residual) <= tol_eff + 1e-12
            if not balance_ok:
                direction = "供给盈余" if residual > 0 else "供给缺口"
                add(
                    "BAL-001",
                    period,
                    row,
                    f"功率平衡残差 {fmt_num(residual)} kW（{direction}），容差 ±{fmt_num(tol_eff)} kW",
                    actual=residual,
                    limit=tol_eff,
                    unit="kW",
                    field="balance",
                )
            residual_to_check.append((period, row, residual, tol_eff))

            # 储能功率限制
            if max_ch is not None and ch > max_ch * (1 - REL_EPS) + EPS:
                add(
                    "BATT-001",
                    period,
                    row,
                    f"充电功率 {fmt_num(ch)} kW 超过上限 {fmt_num(max_ch)} kW",
                    actual=ch,
                    limit=max_ch,
                    unit="kW",
                    field="battery_charge_kw",
                )
            if max_dis is not None and dis > max_dis * (1 - REL_EPS) + EPS:
                add(
                    "BATT-002",
                    period,
                    row,
                    f"放电功率 {fmt_num(dis)} kW 超过上限 {fmt_num(max_dis)} kW",
                    actual=dis,
                    limit=max_dis,
                    unit="kW",
                    field="battery_discharge_kw",
                )
            if ch > EPS and dis > EPS and not allow_sim:
                add(
                    "BATT-003",
                    period,
                    row,
                    f"同一时段同时充电 {fmt_num(ch)} kW 与放电 {fmt_num(dis)} kW",
                    actual=ch + dis,
                    limit="仅充电或仅放电",
                    unit="kW",
                    field="battery_charge_kw/battery_discharge_kw",
                )

            # 电网
            if g_imp is not None and gb > g_imp * (1 - REL_EPS) + EPS:
                add(
                    "GRID-001",
                    period,
                    row,
                    f"购电功率 {fmt_num(gb)} kW 超过电网交换上限 {fmt_num(g_imp)} kW",
                    actual=gb,
                    limit=g_imp,
                    unit="kW",
                    field="grid_buy_kw",
                )
            if g_exp is not None and gs > g_exp * (1 - REL_EPS) + EPS:
                add(
                    "GRID-002",
                    period,
                    row,
                    f"售电功率 {fmt_num(gs)} kW 超过电网交换上限 {fmt_num(g_exp)} kW",
                    actual=gs,
                    limit=g_exp,
                    unit="kW",
                    field="grid_sell_kw",
                )
            if gb > EPS and gs > EPS:
                add(
                    "GRID-003",
                    period,
                    row,
                    f"同一时段同时购电 {fmt_num(gb)} kW 与售电 {fmt_num(gs)} kW",
                    actual=gb + gs,
                    limit="仅购电或仅售电",
                    unit="kW",
                    field="grid_buy_kw/grid_sell_kw",
                )

            # SOC 递推
            if chain_ok and dt is not None:
                soc_start_val = cur_soc
                if eff_mode == "both":
                    delta_e = (eta_c * ch - dis / eta_d) * dt
                elif eff_mode == "charge":
                    delta_e = (eta_c * ch - dis) * dt
                elif eff_mode == "discharge":
                    delta_e = (ch - dis / eta_d) * dt
                else:
                    delta_e = (ch - dis) * dt
                soc_end_val = (cur_soc if cur_soc is not None else soc_init) + 100.0 * delta_e / cap  # type: ignore[operator]
                cur_soc = soc_end_val
                soc_values.append(soc_end_val)
                if soc_end_val > soc_max + SOC_EPS:
                    add(
                        "SOC-001",
                        period,
                        row,
                        f"期末 SOC {fmt_num(soc_end_val, 4)}% 超过上限 {fmt_num(soc_max)}%",
                        actual=soc_end_val,
                        limit=soc_max,
                        unit="%",
                        field="soc_end_pct",
                    )
                if soc_end_val < soc_min - SOC_EPS:
                    add(
                        "SOC-002",
                        period,
                        row,
                        f"期末 SOC {fmt_num(soc_end_val, 4)}% 低于下限 {fmt_num(soc_min)}%",
                        actual=soc_end_val,
                        limit=soc_min,
                        unit="%",
                        field="soc_end_pct",
                    )
                if declared_soc is not None and abs(declared_soc - soc_end_val) > soc_tol + 1e-12:
                    add(
                        "SOC-004",
                        period,
                        row,
                        f"声明 SOC {fmt_num(declared_soc, 4)}% 与递推期末 SOC {fmt_num(soc_end_val, 4)}% 相差 {fmt_num(declared_soc - soc_end_val, 4)} 个百分点（容差 ±{fmt_num(soc_tol)}）",
                        actual=declared_soc,
                        limit=soc_end_val,
                        unit="%",
                        field="soc_pct",
                    )
            else:
                if chain_ok and dt is None:
                    chain_ok = False
                    cur_soc = None
                # 无法递推时：对声明的 SOC 做上下限检查
                if declared_soc is not None and 0 <= declared_soc <= 100:
                    if declared_soc > soc_max + SOC_EPS:
                        add(
                            "SOC-001",
                            period,
                            row,
                            f"声明 SOC {fmt_num(declared_soc, 4)}% 超过上限 {fmt_num(soc_max)}%",
                            actual=declared_soc,
                            limit=soc_max,
                            unit="%",
                            field="soc_pct",
                        )
                    if declared_soc < soc_min - SOC_EPS:
                        add(
                            "SOC-002",
                            period,
                            row,
                            f"声明 SOC {fmt_num(declared_soc, 4)}% 低于下限 {fmt_num(soc_min)}%",
                            actual=declared_soc,
                            limit=soc_min,
                            unit="%",
                            field="soc_pct",
                        )

            # 备用容量
            if cap is not None and (soc_end_val is not None or soc_start_val is not None):
                basis = soc_end_val if res_basis == "end" else soc_start_val
                if basis is not None:
                    e_usable = max(0.0, (basis - soc_min) / 100.0 * cap)
                    e_headroom = max(0.0, (soc_max - basis) / 100.0 * cap)
                    p_dis_cap = e_usable * eta_d / horizon
                    if max_dis is not None:
                        p_dis_cap = min(p_dis_cap, max_dis)
                    p_ch_cap = e_headroom / (eta_c * horizon)
                    if max_ch is not None:
                        p_ch_cap = min(p_ch_cap, max_ch)
                    per = profile.get(period, {})
                    req_dis = per.get("reserve_discharge_kw", res_dis_req_global)
                    req_ch = per.get("reserve_charge_kw", res_ch_req_global)
                    req_soc = per.get("reserve_soc_kwh", res_soc_req_global)
                    if req_dis and req_dis > 0 and p_dis_cap < req_dis * (1 - REL_EPS) - 1e-12:
                        add(
                            "RES-001",
                            period,
                            row,
                            f"放电备用能力 {fmt_num(p_dis_cap)} kW 低于要求 {fmt_num(req_dis)} kW（{res_basis} 口径，{fmt_num(horizon)} h）",
                            actual=p_dis_cap,
                            limit=req_dis,
                            unit="kW",
                            field="reserve_discharge_kw",
                        )
                    if req_ch and req_ch > 0 and p_ch_cap < req_ch * (1 - REL_EPS) - 1e-12:
                        add(
                            "RES-002",
                            period,
                            row,
                            f"充电备用能力 {fmt_num(p_ch_cap)} kW 低于要求 {fmt_num(req_ch)} kW（{res_basis} 口径，{fmt_num(horizon)} h）",
                            actual=p_ch_cap,
                            limit=req_ch,
                            unit="kW",
                            field="reserve_charge_kw",
                        )
                    if req_soc and req_soc > 0 and e_usable < req_soc * (1 - REL_EPS) - 1e-12:
                        add(
                            "RES-003",
                            period,
                            row,
                            f"可用 SOC 能量储备 {fmt_num(e_usable)} kWh 低于要求 {fmt_num(req_soc)} kWh（{res_basis} 口径）",
                            actual=e_usable,
                            limit=req_soc,
                            unit="kWh",
                            field="reserve_soc_kwh",
                        )

            # 能量与统计
            if dt is not None:
                energy_rows += 1
                totals["load"] += load_kw * dt
                totals["served_load"] += (load_kw - shed) * dt
                totals["pv"] += pv * dt
                totals["wind"] += wind * dt
                totals["diesel"] += diesel * dt
                totals["other"] += other * dt
                totals["grid_buy"] += gb * dt
                totals["grid_sell"] += gs * dt
                totals["charge"] += ch * dt
                totals["discharge"] += dis * dt
                totals["curtail"] += curtail * dt
                totals["load_shed"] += shed * dt
            peaks["load_kw"] = max(peaks["load_kw"], load_kw)
            peaks["grid_import_kw"] = max(peaks["grid_import_kw"], gb)
            peaks["grid_export_kw"] = max(peaks["grid_export_kw"], gs)
            peaks["charge_kw"] = max(peaks["charge_kw"], ch)
            peaks["discharge_kw"] = max(peaks["discharge_kw"], dis)
            peaks["abs_balance_residual_kw"] = max(peaks["abs_balance_residual_kw"], abs(residual))

            if curtail > EPS:
                events.append({"type": "curtailment", "period": period, "row": row, "power_kw": r6(curtail), "energy_kwh": r6(curtail * dt) if dt is not None else None})
            if shed > EPS:
                events.append({"type": "load_shed", "period": period, "row": row, "power_kw": r6(shed), "energy_kwh": r6(shed * dt) if dt is not None else None})
        elif chain_ok:
            chain_ok = False
            cur_soc = None

        period_out.append(
            {
                "period": period,
                "row": row,
                "duration_h": r6(dt) if dt is not None else None,
                "load_kw": r6(load_val) if load_val is not None else None,
                "pv_kw": r6(vals.get("pv_kw", 0.0)),
                "wind_kw": r6(vals.get("wind_kw", 0.0)),
                "diesel_kw": r6(vals.get("diesel_kw", 0.0)),
                "other_kw": r6(vals.get("other_kw", 0.0)),
                "grid_buy_kw": r6(vals.get("grid_buy_kw", 0.0)),
                "grid_sell_kw": r6(vals.get("grid_sell_kw", 0.0)),
                "battery_charge_kw": r6(vals.get("battery_charge_kw", 0.0)),
                "battery_discharge_kw": r6(vals.get("battery_discharge_kw", 0.0)),
                "curtail_kw": r6(vals.get("curtail_kw", 0.0)),
                "load_shed_kw": r6(vals.get("load_shed_kw", 0.0)),
                "soc_reported_pct": r6(declared_soc) if declared_soc is not None else None,
                "soc_start_pct": r6(soc_start_val) if soc_start_val is not None else None,
                "soc_end_pct": r6(soc_end_val) if soc_end_val is not None else None,
                "balance_residual_kw": r6(residual) if residual is not None else None,
                "balance_ok": balance_ok,
            }
        )

    # ---- 末段 / 循环结束 SOC 条件 ----
    final_soc: Optional[float] = None
    if chain_ok and cur_soc is not None:
        final_soc = cur_soc
    end_checks_requested = soc_end_target is not None or cyclic
    if end_checks_requested:
        if final_soc is None:
            not_evaluated.append(
                {
                    "check": "end_soc",
                    "reason": "无法递推末时段 SOC（需 --capacity-kwh、--soc-init 且各时段时长有效），未检查末段/循环 SOC 条件",
                }
            )
        else:
            last_row = records[-1]["row"] if records else None
            last_period = records[-1]["period"] if records else None
            if soc_end_target is not None and abs(final_soc - soc_end_target) > soc_end_tol + 1e-12:
                add(
                    "SOC-005",
                    last_period,
                    last_row,
                    f"末时段 SOC {fmt_num(final_soc, 4)}% 与目标 {fmt_num(soc_end_target)}% 相差 {fmt_num(final_soc - soc_end_target, 4)} 个百分点（容差 ±{fmt_num(soc_end_tol)}）",
                    actual=final_soc,
                    limit=soc_end_target,
                    unit="%",
                    field="soc_end_pct",
                )
            if cyclic and soc_init is not None and abs(final_soc - soc_init) > cyclic_tol + 1e-12:
                add(
                    "SOC-006",
                    last_period,
                    last_row,
                    f"循环调度末时段 SOC {fmt_num(final_soc, 4)}% 未回到初始 SOC {fmt_num(soc_init)}%（相差 {fmt_num(final_soc - soc_init, 4)} 个百分点，容差 ±{fmt_num(cyclic_tol)}）",
                    actual=final_soc,
                    limit=soc_init,
                    unit="%",
                    field="soc_end_pct",
                )

    # ---- 未评估项 ----
    if cap is None or soc_init is None:
        reasons = []
        if cap is None:
            reasons.append("--capacity-kwh")
        if soc_init is None:
            reasons.append("--soc-init")
        not_evaluated.append(
            {
                "check": "soc_recursion",
                "reason": f"未提供 {' 与 '.join(reasons)}，无法按容量递推 SOC；SOC 上下限仅按输入声明的 SOC 列检查",
            }
        )
        not_evaluated.append(
            {"check": "soc_echo", "reason": "无法递推 SOC，未做声明 SOC 与递推值的一致性（能量守恒）校验"}
        )
    if max_ch is None and max_dis is None:
        not_evaluated.append({"check": "battery_power_limits", "reason": "未提供 --max-charge-kw / --max-discharge-kw，未检查储能充放电功率上限"})
    elif max_ch is None:
        not_evaluated.append({"check": "battery_charge_limit", "reason": "未提供 --max-charge-kw，未检查充电功率上限"})
    elif max_dis is None:
        not_evaluated.append({"check": "battery_discharge_limit", "reason": "未提供 --max-discharge-kw，未检查放电功率上限"})
    if g_imp is None:
        not_evaluated.append({"check": "grid_import_limit", "reason": "未提供 --grid-import-limit-kw，未检查购电上限"})
    if g_exp is None:
        not_evaluated.append({"check": "grid_export_limit", "reason": "未提供 --grid-export-limit-kw，未检查售电上限"})
    reserve_requested = any(v and v > 0 for v in (res_dis_req_global, res_ch_req_global, res_soc_req_global)) or any(
        any(v > 0 for v in item.values()) for item in profile.values()
    )
    if reserve_requested:
        if cap is None or soc_init is None:
            not_evaluated.append({"check": "reserve", "reason": "需 --capacity-kwh 与 --soc-init 递推 SOC 才能评估备用能力"})
    else:
        not_evaluated.append(
            {
                "check": "reserve",
                "reason": "未提供备用容量要求（--reserve-discharge-kw / --reserve-charge-kw / --reserve-soc-kwh 或 --reserve-profile）",
            }
        )

    # ---- 汇总 ----
    findings.sort(key=lambda f: (f["period"] if f["period"] is not None else 0, RULE_ORDER.get(f["rule_id"], 999), f["row"] or 0, f["rule_id"]))
    counts = {"error": 0, "warn": 0, "info": 0}
    rule_counts: Dict[str, int] = {}
    for f in findings:
        counts[f["severity"]] = counts.get(f["severity"], 0) + 1
        rule_counts[f["rule_id"]] = rule_counts.get(f["rule_id"], 0) + 1
    if counts["error"]:
        max_sev = "error"
    elif counts["warn"]:
        max_sev = "warn"
    elif counts["info"]:
        max_sev = "info"
    else:
        max_sev = "none"

    summary = {
        "period_count": len(records),
        "checked_period_count": checked_rows,
        "violation_count": len(findings),
        "error_count": counts["error"],
        "warn_count": counts["warn"],
        "info_count": counts["info"],
        "max_severity": max_sev,
        "rule_counts": dict(sorted(rule_counts.items())),
        "energy_period_count": energy_rows,
        "total_load_kwh": r6(totals["load"]),
        "total_served_load_kwh": r6(totals["served_load"]),
        "total_pv_kwh": r6(totals["pv"]),
        "total_wind_kwh": r6(totals["wind"]),
        "total_diesel_kwh": r6(totals["diesel"]),
        "total_other_kwh": r6(totals["other"]),
        "total_renewable_kwh": r6(totals["pv"] + totals["wind"]),
        "total_grid_buy_kwh": r6(totals["grid_buy"]),
        "total_grid_sell_kwh": r6(totals["grid_sell"]),
        "total_battery_charge_kwh": r6(totals["charge"]),
        "total_battery_discharge_kwh": r6(totals["discharge"]),
        "battery_throughput_kwh": r6(totals["charge"] + totals["discharge"]),
        "total_curtailment_kwh": r6(totals["curtail"]),
        "total_load_shed_kwh": r6(totals["load_shed"]),
        "soc_init_pct": r6(soc_init) if soc_init is not None else None,
        "soc_final_pct": r6(final_soc) if final_soc is not None else None,
        "soc_min_seen_pct": r6(min(soc_values)) if soc_values else None,
        "soc_max_seen_pct": r6(max(soc_values)) if soc_values else None,
        "max_load_kw": r6(peaks["load_kw"]),
        "max_grid_import_kw": r6(peaks["grid_import_kw"]),
        "max_grid_export_kw": r6(peaks["grid_export_kw"]),
        "max_battery_charge_kw": r6(peaks["charge_kw"]),
        "max_battery_discharge_kw": r6(peaks["discharge_kw"]),
        "max_abs_balance_residual_kw": r6(peaks["abs_balance_residual_kw"]),
    }

    assumptions = [
        "单位统一为 kW / kWh / h；若计划以 MW 给出请先换算（1 MW = 1000 kW）。",
        "功率平衡：残差 = [pv + wind + diesel + other + grid_buy + battery_discharge] − [load − load_shed + grid_sell + battery_charge + curtail]；|残差| ≤ max(balance_tol_kw, balance_tol_rel × 供给/需求较大者)。",
        f"SOC 递推（eff_mode={eff_mode}）：ΔE = ({'η_c·P_ch' if eff_mode in ('both', 'charge') else 'P_ch'} − {'P_dis/η_d' if eff_mode in ('both', 'discharge') else 'P_dis'})·Δt，SOC_end = SOC_start + 100·ΔE/C；输入 soc 列视为时段末 SOC。",
        f"效率：η_charge={fmt_num(eta_c, 4)}（充电侧），η_discharge={fmt_num(eta_d, 4)}（放电侧）；仅在单侧计效率时可用 --eff-mode charge|discharge 或把另一侧效率设为 1。",
        f"备用能力（{res_basis} 口径，持续 {fmt_num(horizon)} h）：放电备用 P_cap=min(P_dis_max, E_usable·η_d/H)，E_usable=max(0,(SOC−SOC_min)/100·C)；充电备用 P_cap=min(P_ch_max, E_headroom/(η_c·H))，E_headroom=max(0,(SOC_max−SOC)/100·C)；SOC 储备=E_usable。",
        "弃电/切负荷按 0 ≤ curtail ≤ pv+wind、0 ≤ load_shed ≤ load 检查，并在统计与 events 中逐时段记录。",
    ]
    disclaimer = "本报告为基于给定输入与参数的离线约束核查，不替代 EMS 实时控制、继电保护整定、安全稳定校核与现场运行规程；参数口径由使用者负责核对。"

    return {
        "tool": TOOL_NAME,
        "version": TOOL_VERSION,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "input": input_meta or {},
        "parameters": params,
        "summary": summary,
        "findings": findings,
        "events": events,
        "periods": period_out,
        "not_evaluated": not_evaluated,
        "assumptions": assumptions,
        "disclaimer": disclaimer,
    }


# ---------------------------------------------------------------------------
# 报告渲染
# ---------------------------------------------------------------------------
def md_cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ").strip()


def render_markdown(report: Dict[str, Any]) -> str:
    s = report["summary"]
    inp = report.get("input", {})
    fail_on = report.get("fail_on", "error")
    verdict = "不通过" if report.get("failed") else "通过"
    lines: List[str] = []
    lines.append("# 微电网/储能调度方案核查报告")
    lines.append("")
    lines.append(f"- 工具：{report['tool']} {report['version']}")
    lines.append(f"- 生成时间（UTC）：{report['generated_at']}")
    lines.append(f"- 输入：`{inp.get('file', '-')}`（格式 {inp.get('format', '-')}），共 {s['period_count']} 个时段")
    lines.append(f"- 结论：**{verdict}**（退出阈值 fail-on={fail_on}）")
    lines.append(
        f"- 违规/告警：{s['violation_count']} 条（error {s['error_count']} / warn {s['warn_count']} / info {s['info_count']}），最严重程度：{s['max_severity']}"
    )
    lines.append("")

    lines.append("## 关键统计")
    lines.append("")
    lines.append("| 指标 | 数值 |")
    lines.append("|---|---|")
    stat_rows = [
        ("总负荷电量 (kWh)", s["total_load_kwh"]),
        ("实际供电负荷电量 (kWh)", s["total_served_load_kwh"]),
        ("光伏发电量 (kWh)", s["total_pv_kwh"]),
        ("风电发电量 (kWh)", s["total_wind_kwh"]),
        ("柴油/其他电源电量 (kWh)", r6((s["total_diesel_kwh"] or 0) + (s["total_other_kwh"] or 0))),
        ("电网购电量 (kWh)", s["total_grid_buy_kwh"]),
        ("电网售电量 (kWh)", s["total_grid_sell_kwh"]),
        ("储能充电量 (kWh，母线侧)", s["total_battery_charge_kwh"]),
        ("储能放电量 (kWh，母线侧)", s["total_battery_discharge_kwh"]),
        ("储能吞吐量 (kWh，充+放)", s["battery_throughput_kwh"]),
        ("弃电总量 (kWh)", s["total_curtailment_kwh"]),
        ("切负荷总量 (kWh)", s["total_load_shed_kwh"]),
        ("初始 SOC (%)", s["soc_init_pct"]),
        ("末时段 SOC (%)", s["soc_final_pct"]),
        ("SOC 最低/最高（含初值，%）", f"{fmt_num(s['soc_min_seen_pct'], 3)} / {fmt_num(s['soc_max_seen_pct'], 3)}" if s["soc_min_seen_pct"] is not None else "-"),
        ("最大功率平衡残差绝对值 (kW)", s["max_abs_balance_residual_kw"]),
        ("最大负荷 (kW)", s["max_load_kw"]),
        ("最大购电/售电 (kW)", f"{fmt_num(s['max_grid_import_kw'])} / {fmt_num(s['max_grid_export_kw'])}"),
        ("最大充/放电 (kW)", f"{fmt_num(s['max_battery_charge_kw'])} / {fmt_num(s['max_battery_discharge_kw'])}"),
    ]
    for k, v in stat_rows:
        lines.append(f"| {md_cell(k)} | {md_cell(v)} |")
    lines.append("")

    lines.append("## 违规明细")
    lines.append("")
    if not report["findings"]:
        lines.append("无违规或告警项。")
    else:
        lines.append("| 规则 | 严重度 | 时段 | 行号 | 实际值 | 限值 | 说明 | 建议 |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for f in report["findings"]:
            unit = f.get("unit") or ""
            actual = "-" if f["actual"] is None else f"{fmt_num(f['actual'], 4)}" + (f" {unit}" if unit else "")
            lim = f["limit"]
            if lim is None:
                lim_txt = "-"
            elif isinstance(lim, (int, float)) and not isinstance(lim, bool):
                lim_txt = fmt_num(lim, 4) + (f" {unit}" if unit else "")
            else:
                lim_txt = str(lim)
            lines.append(
                f"| {f['rule_id']} | {f['severity']} | {f['period'] if f['period'] is not None else '-'} | "
                f"{f['row'] if f['row'] is not None else '-'} | {md_cell(actual)} | {md_cell(lim_txt)} | "
                f"{md_cell(f['message'])} | {md_cell(f['suggestion'])} |"
            )
    lines.append("")

    lines.append("## 逐时段结果")
    lines.append("")
    if report["periods"]:
        lines.append("| 时段 | 行号 | 时长 h | 负荷 kW | 可再生 kW | 购/售电 kW | 充/放电 kW | 平衡残差 kW | 期初 SOC % | 期末 SOC % | 声明 SOC % |")
        lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
        for p in report["periods"]:
            lines.append(
                "| {period} | {row} | {dt} | {load} | {ren} | {gb}/{gs} | {ch}/{dis} | {res} | {s0} | {s1} | {sr} |".format(
                    period=p["period"],
                    row=p["row"],
                    dt=fmt_num(p["duration_h"], 4),
                    load=fmt_num(p["load_kw"], 3),
                    ren=fmt_num((p["pv_kw"] or 0) + (p["wind_kw"] or 0), 3),
                    gb=fmt_num(p["grid_buy_kw"], 3),
                    gs=fmt_num(p["grid_sell_kw"], 3),
                    ch=fmt_num(p["battery_charge_kw"], 3),
                    dis=fmt_num(p["battery_discharge_kw"], 3),
                    res=fmt_num(p["balance_residual_kw"], 4),
                    s0=fmt_num(p["soc_start_pct"], 4),
                    s1=fmt_num(p["soc_end_pct"], 4),
                    sr=fmt_num(p["soc_reported_pct"], 4),
                )
            )
    else:
        lines.append("无时段记录。")
    lines.append("")

    if report["events"]:
        lines.append("## 弃电/切负荷记录")
        lines.append("")
        lines.append("| 类型 | 时段 | 行号 | 功率 kW | 电量 kWh |")
        lines.append("|---|---|---|---|---|")
        for ev in report["events"]:
            lines.append(
                f"| {ev['type']} | {ev['period']} | {ev['row']} | {fmt_num(ev['power_kw'], 3)} | {fmt_num(ev['energy_kwh'], 4)} |"
            )
        lines.append("")

    if report["not_evaluated"]:
        lines.append("## 未评估项")
        lines.append("")
        for item in report["not_evaluated"]:
            lines.append(f"- `{item['check']}`：{item['reason']}")
        lines.append("")

    lines.append("## 参数回显")
    lines.append("")
    lines.append("| 参数 | 值 |")
    lines.append("|---|---|")
    for k in sorted(report["parameters"].keys()):
        lines.append(f"| {k} | {md_cell(fmt_num(report['parameters'][k], 6) if isinstance(report['parameters'][k], float) else report['parameters'][k])} |")
    lines.append("")

    lines.append("## 口径与假设")
    lines.append("")
    for a in report["assumptions"]:
        lines.append(f"- {a}")
    lines.append("")
    lines.append(f"> {report['disclaimer']}")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="dispatch_check.py",
        description="微电网/储能调度方案约束核查：检查功率平衡、SOC 上下限、充放电功率、备用容量、电网交换、末段 SOC 等约束，输出 Markdown/JSON 报告。",
        epilog="退出码：0 = 通过（未触发 --fail-on 阈值）；1 = 存在达到阈值的违规；2 = 输入/参数错误。",
    )
    p.add_argument("input", nargs="?", help="调度计划文件（CSV 或 JSON）")
    p.add_argument("--input", dest="input_opt", metavar="PATH", help="调度计划文件（也可用位置参数）")
    p.add_argument("--format", choices=("csv", "json"), help="输入格式（默认按扩展名/内容判断）")
    p.add_argument("--version", action="version", version=f"{TOOL_NAME} {TOOL_VERSION}")

    g = p.add_argument_group("储能参数")
    g.add_argument("--capacity-kwh", type=float, help="储能额定容量 C（kWh）")
    g.add_argument("--soc-min", type=float, default=10.0, metavar="PCT", help="SOC 下限（%%，默认 10）")
    g.add_argument("--soc-max", type=float, default=90.0, metavar="PCT", help="SOC 上限（%%，默认 90）")
    g.add_argument("--soc-init", type=float, metavar="PCT", help="初始 SOC（%%，第 1 时段开始前）；给出后才能递推 SOC")
    g.add_argument("--max-charge-kw", type=float, help="最大充电功率（kW）")
    g.add_argument("--max-discharge-kw", type=float, help="最大放电功率（kW）")
    g.add_argument("--eta-charge", type=float, default=0.95, metavar="EFF", help="充电效率 η_c（0<EFF≤1，默认 0.95）")
    g.add_argument("--eta-discharge", type=float, default=0.95, metavar="EFF", help="放电效率 η_d（0<EFF≤1，默认 0.95）")
    g.add_argument(
        "--eff-mode",
        choices=EFF_MODE_CHOICES,
        default="both",
        help="效率口径：both=充乘η_c、放除η_d（默认）；charge=仅充电计η_c；discharge=仅放电计η_d；none=不计效率",
    )
    g.add_argument("--soc-tol-pct", type=float, default=0.5, metavar="PP", help="声明 SOC 与递推 SOC 的允许偏差（百分点，默认 0.5）")
    g.add_argument("--soc-end", type=float, metavar="PCT", help="末时段 SOC 目标值（百分点）")
    g.add_argument("--soc-end-tol", type=float, default=0.5, metavar="PP", help="末时段 SOC 目标允许偏差（百分点，默认 0.5）")
    g.add_argument("--cyclic", action="store_true", help="循环调度：要求末时段 SOC 回到初始 SOC")
    g.add_argument("--cyclic-tol", type=float, metavar="PP", help="循环调度末 SOC 允许偏差（百分点，默认同 --soc-end-tol）")
    g.add_argument(
        "--allow-simultaneous-charge-discharge",
        action="store_true",
        help="允许同一时段同时充电与放电（默认视为违规 BATT-003）",
    )

    g2 = p.add_argument_group("电网与平衡")
    g2.add_argument("--grid-import-limit-kw", type=float, help="电网购电功率上限（kW）")
    g2.add_argument("--grid-export-limit-kw", type=float, help="电网售电功率上限（kW）")
    g2.add_argument("--balance-tol-kw", type=float, default=0.1, metavar="KW", help="功率平衡绝对容差（kW，默认 0.1）")
    g2.add_argument(
        "--balance-tol-rel",
        type=float,
        default=0.0,
        metavar="FRAC",
        help="功率平衡相对容差（占当期供给/需求较大者的比例，默认 0；如 0.001 表示 0.1%%）",
    )

    g3 = p.add_argument_group("备用容量")
    g3.add_argument("--reserve-discharge-kw", type=float, help="放电备用有功要求（kW，默认口径为期末可维持 --reserve-horizon-h 小时）")
    g3.add_argument("--reserve-charge-kw", type=float, help="充电备用有功要求（kW）")
    g3.add_argument("--reserve-soc-kwh", type=float, help="可用 SOC 能量储备要求（kWh，高于 SOC 下限的可放电能量）")
    g3.add_argument("--reserve-horizon-h", type=float, default=1.0, metavar="H", help="备用持续时长（h，默认 1.0）")
    g3.add_argument("--reserve-basis", choices=RESERVE_BASIS_CHOICES, default="end", help="备用能力取值口径：end=时段末 SOC（默认），start=时段初 SOC")
    g3.add_argument("--reserve-profile", metavar="PATH", help="逐时段备用要求文件（CSV/JSON，字段 period,reserve_discharge_kw,reserve_charge_kw,reserve_soc_kwh）")

    g4 = p.add_argument_group("输入与输出")
    g4.add_argument("--default-dt-h", type=float, metavar="H", help="输入未给出时长时的默认时段时长（h）")
    g4.add_argument("--json", action="store_true", help="stdout 输出 JSON 而不是 Markdown")
    g4.add_argument("--out-json", metavar="PATH", help="把完整 JSON 报告写入文件")
    g4.add_argument("--out-md", metavar="PATH", help="把 Markdown 报告写入文件")
    g4.add_argument("--quiet", action="store_true", help="不向 stdout 打印报告（仍写 --out-* 文件与退出码）")
    g4.add_argument(
        "--fail-on",
        choices=FAIL_ON_CHOICES,
        default="error",
        help="退出阈值：存在 >= 该严重度的违规时退出码 1（默认 error；never 恒为 0）",
    )
    return p


def validate_args(args: argparse.Namespace) -> List[str]:
    errs: List[str] = []
    if args.capacity_kwh is not None and args.capacity_kwh <= 0:
        errs.append("--capacity-kwh 必须大于 0")
    if not (0 <= args.soc_min < args.soc_max <= 100):
        errs.append("要求 0 ≤ --soc-min < --soc-max ≤ 100")
    if args.soc_init is not None and not (0 <= args.soc_init <= 100):
        errs.append("--soc-init 必须在 0–100 之间")
    if args.soc_end is not None and not (0 <= args.soc_end <= 100):
        errs.append("--soc-end 必须在 0–100 之间")
    for name in ("max_charge_kw", "max_discharge_kw", "grid_import_limit_kw", "grid_export_limit_kw"):
        v = getattr(args, name)
        if v is not None and v < 0:
            errs.append(f"--{name.replace('_', '-')} 不能为负")
    for name in ("eta_charge", "eta_discharge"):
        v = getattr(args, name)
        if not (0 < v <= 1.0 + 1e-12):
            errs.append(f"--{name.replace('_', '-')} 必须在 (0, 1] 内")
    for name in ("soc_tol_pct", "soc_end_tol", "balance_tol_kw", "balance_tol_rel"):
        v = getattr(args, name)
        if v < 0:
            errs.append(f"--{name.replace('_', '-')} 不能为负")
    if args.cyclic_tol is not None and args.cyclic_tol < 0:
        errs.append("--cyclic-tol 不能为负")
    if args.reserve_horizon_h <= 0:
        errs.append("--reserve-horizon-h 必须大于 0")
    for name in ("reserve_discharge_kw", "reserve_charge_kw", "reserve_soc_kwh"):
        v = getattr(args, name)
        if v is not None and v < 0:
            errs.append(f"--{name.replace('_', '-')} 不能为负")
    if args.default_dt_h is not None and args.default_dt_h <= 0:
        errs.append("--default-dt-h 必须大于 0")
    return errs


def _failed(findings: List[Dict[str, Any]], fail_on: str) -> bool:
    if fail_on == "never":
        return False
    threshold = SEVERITY_ORDER[fail_on]
    return any(SEVERITY_ORDER.get(f["severity"], 0) >= threshold for f in findings)


def main(argv: Optional[List[str]] = None) -> int:
    enable_utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)

    input_path = args.input_opt or args.input
    if not input_path:
        parser.print_usage(sys.stderr)
        print("参数错误：请提供调度计划输入文件（位置参数或 --input）。", file=sys.stderr)
        return 2

    errs = validate_args(args)
    if errs:
        for e in errs:
            print(f"参数错误：{e}", file=sys.stderr)
        return 2

    path = Path(input_path)
    try:
        fmt, records = load_plan(path, args.format)
        reserve_profile = load_reserve_profile(Path(args.reserve_profile)) if args.reserve_profile else None
    except InputError as exc:
        print(f"输入错误：{exc}", file=sys.stderr)
        return 2

    params: Dict[str, Any] = {
        "capacity_kwh": args.capacity_kwh,
        "soc_min_pct": args.soc_min,
        "soc_max_pct": args.soc_max,
        "soc_init_pct": args.soc_init,
        "soc_end_pct": args.soc_end,
        "soc_end_tol_pp": args.soc_end_tol,
        "cyclic": bool(args.cyclic),
        "cyclic_tol_pp": args.cyclic_tol if args.cyclic_tol is not None else args.soc_end_tol,
        "max_charge_kw": args.max_charge_kw,
        "max_discharge_kw": args.max_discharge_kw,
        "eta_charge": args.eta_charge,
        "eta_discharge": args.eta_discharge,
        "eff_mode": args.eff_mode,
        "grid_import_limit_kw": args.grid_import_limit_kw,
        "grid_export_limit_kw": args.grid_export_limit_kw,
        "allow_simultaneous_charge_discharge": bool(args.allow_simultaneous_charge_discharge),
        "balance_tol_kw": args.balance_tol_kw,
        "balance_tol_rel": args.balance_tol_rel,
        "soc_tol_pp": args.soc_tol_pct,
        "reserve_discharge_kw": args.reserve_discharge_kw,
        "reserve_charge_kw": args.reserve_charge_kw,
        "reserve_soc_kwh": args.reserve_soc_kwh,
        "reserve_horizon_h": args.reserve_horizon_h,
        "reserve_basis": args.reserve_basis,
        "reserve_profile": Path(args.reserve_profile).name if args.reserve_profile else None,
        "default_dt_h": args.default_dt_h,
        "fail_on": args.fail_on,
    }
    input_meta = {"file": path.name, "format": fmt, "record_count": len(records)}

    report = check_plan(records, params, reserve_profile=reserve_profile, input_meta=input_meta)
    failed = _failed(report["findings"], args.fail_on)
    report["fail_on"] = args.fail_on
    report["failed"] = failed
    report["verdict"] = "fail" if failed else "pass"

    md_text = render_markdown(report)
    json_text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"

    try:
        if args.out_json:
            p = Path(args.out_json)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json_text, encoding="utf-8")
        if args.out_md:
            p = Path(args.out_md)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(md_text, encoding="utf-8")
    except OSError as exc:
        print(f"输出错误：无法写入报告文件：{exc.__class__.__name__}", file=sys.stderr)
        return 2

    if not args.quiet:
        if args.json:
            sys.stdout.write(json_text)
        else:
            sys.stdout.write(md_text)

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
