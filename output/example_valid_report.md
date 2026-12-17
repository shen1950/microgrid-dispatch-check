# 微电网/储能调度方案核查报告

- 工具：microgrid-dispatch-check 1.0.0
- 生成时间（UTC）：2026-12-17T19:00:20Z
- 输入：`example_valid.json`（格式 json），共 4 个时段
- 结论：**通过**（退出阈值 fail-on=error）
- 违规/告警：0 条（error 0 / warn 0 / info 0），最严重程度：none

## 关键统计

| 指标 | 数值 |
|---|---|
| 总负荷电量 (kWh) | 1800.0 |
| 实际供电负荷电量 (kWh) | 1800.0 |
| 光伏发电量 (kWh) | 800.0 |
| 风电发电量 (kWh) | 100.0 |
| 柴油/其他电源电量 (kWh) | 0.0 |
| 电网购电量 (kWh) | 1000.0 |
| 电网售电量 (kWh) | 0.0 |
| 储能充电量 (kWh，母线侧) | 300.0 |
| 储能放电量 (kWh，母线侧) | 200.0 |
| 储能吞吐量 (kWh，充+放) | 500.0 |
| 弃电总量 (kWh) | 0.0 |
| 切负荷总量 (kWh) | 0.0 |
| 初始 SOC (%) | 50.0 |
| 末时段 SOC (%) | 57.447368 |
| SOC 最低/最高（含初值，%） | 38.447 / 59.5 |
| 最大功率平衡残差绝对值 (kW) | 0.0 |
| 最大负荷 (kW) | 600.0 |
| 最大购电/售电 (kW) | 500 / 0 |
| 最大充/放电 (kW) | 200 / 100 |

## 违规明细

无违规或告警项。

## 逐时段结果

| 时段 | 行号 | 时长 h | 负荷 kW | 可再生 kW | 购/售电 kW | 充/放电 kW | 平衡残差 kW | 期初 SOC % | 期末 SOC % | 声明 SOC % |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 1 | 1 | 500 | 200 | 400/0 | 100/0 | 0 | 50 | 59.5 | 59.5 |
| 2 | 2 | 1 | 600 | 400 | 100/0 | 0/100 | 0 | 59.5 | 48.9737 | 48.9737 |
| 3 | 3 | 1 | 400 | 300 | 0/0 | 0/100 | 0 | 48.9737 | 38.4474 | 38.4474 |
| 4 | 4 | 1 | 300 | 0 | 500/0 | 200/0 | 0 | 38.4474 | 57.4474 | 57.4474 |

## 参数回显

| 参数 | 值 |
|---|---|
| allow_simultaneous_charge_discharge | False |
| balance_tol_kw | 0.1 |
| balance_tol_rel | 0 |
| capacity_kwh | 1000 |
| cyclic | False |
| cyclic_tol_pp | 0.5 |
| default_dt_h | None |
| eff_mode | both |
| eta_charge | 0.95 |
| eta_discharge | 0.95 |
| fail_on | error |
| grid_export_limit_kw | 500 |
| grid_import_limit_kw | 800 |
| max_charge_kw | 300 |
| max_discharge_kw | 300 |
| reserve_basis | end |
| reserve_charge_kw | 50 |
| reserve_discharge_kw | 50 |
| reserve_horizon_h | 1 |
| reserve_profile | None |
| reserve_soc_kwh | 50 |
| soc_end_pct | 57.45 |
| soc_end_tol_pp | 0.5 |
| soc_init_pct | 50 |
| soc_max_pct | 90 |
| soc_min_pct | 10 |
| soc_tol_pp | 0.5 |

## 口径与假设

- 单位统一为 kW / kWh / h；若计划以 MW 给出请先换算（1 MW = 1000 kW）。
- 功率平衡：残差 = [pv + wind + diesel + other + grid_buy + battery_discharge] − [load − load_shed + grid_sell + battery_charge + curtail]；|残差| ≤ max(balance_tol_kw, balance_tol_rel × 供给/需求较大者)。
- SOC 递推（eff_mode=both）：ΔE = (η_c·P_ch − P_dis/η_d)·Δt，SOC_end = SOC_start + 100·ΔE/C；输入 soc 列视为时段末 SOC。
- 效率：η_charge=0.95（充电侧），η_discharge=0.95（放电侧）；仅在单侧计效率时可用 --eff-mode charge|discharge 或把另一侧效率设为 1。
- 备用能力（end 口径，持续 1 h）：放电备用 P_cap=min(P_dis_max, E_usable·η_d/H)，E_usable=max(0,(SOC−SOC_min)/100·C)；充电备用 P_cap=min(P_ch_max, E_headroom/(η_c·H))，E_headroom=max(0,(SOC_max−SOC)/100·C)；SOC 储备=E_usable。
- 弃电/切负荷按 0 ≤ curtail ≤ pv+wind、0 ≤ load_shed ≤ load 检查，并在统计与 events 中逐时段记录。

> 本报告为基于给定输入与参数的离线约束核查，不替代 EMS 实时控制、继电保护整定、安全稳定校核与现场运行规程；参数口径由使用者负责核对。
