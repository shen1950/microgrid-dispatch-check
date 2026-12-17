# 微电网/储能调度方案核查报告

- 工具：microgrid-dispatch-check 1.0.0
- 生成时间（UTC）：2026-12-17T19:00:20Z
- 输入：`example_violations.json`（格式 json），共 5 个时段
- 结论：**不通过**（退出阈值 fail-on=error）
- 违规/告警：11 条（error 11 / warn 0 / info 0），最严重程度：error

## 关键统计

| 指标 | 数值 |
|---|---|
| 总负荷电量 (kWh) | 1500.0 |
| 实际供电负荷电量 (kWh) | 1500.0 |
| 光伏发电量 (kWh) | 1050.0 |
| 风电发电量 (kWh) | 0.0 |
| 柴油/其他电源电量 (kWh) | 0.0 |
| 电网购电量 (kWh) | 750.0 |
| 电网售电量 (kWh) | 400.0 |
| 储能充电量 (kWh，母线侧) | 150.0 |
| 储能放电量 (kWh，母线侧) | 250.0 |
| 储能吞吐量 (kWh，充+放) | 400.0 |
| 弃电总量 (kWh) | 0.0 |
| 切负荷总量 (kWh) | 0.0 |
| 初始 SOC (%) | 50.0 |
| 末时段 SOC (%) | None |
| SOC 最低/最高（含初值，%） | 50 / 64.25 |
| 最大功率平衡残差绝对值 (kW) | 400.0 |
| 最大负荷 (kW) | 600.0 |
| 最大购电/售电 (kW) | 600 / 350 |
| 最大充/放电 (kW) | 150 / 150 |

## 违规明细

| 规则 | 严重度 | 时段 | 行号 | 实际值 | 限值 | 说明 | 建议 |
|---|---|---|---|---|---|---|---|
| BAL-001 | error | 1 | 1 | 150 kW | 0.1 kW | 功率平衡残差 150 kW（供给盈余），容差 ±0.1 kW | 按 供给(可再生+柴油/其他+购电+放电) = 需求(负荷−切负荷+售电+充电+弃电) 配平；检查漏项、符号或单位（MW/kW）。 |
| BATT-001 | error | 1 | 1 | 150 kW | 100 kW | 充电功率 150 kW 超过上限 100 kW | 降低 battery_charge_kw 或调整其他电源/负荷，使其不超过最大充电功率；同时复核时长对应的能量不越 SOC 上限。 |
| SOC-004 | error | 1 | 1 | 60 % | 64.25 % | 声明 SOC 60% 与递推期末 SOC 64.25% 相差 -4.25 个百分点（容差 ±0.5） | 核对输入的 SOC 列、容量 C、充放电效率与时长；确认 SOC 为时段末值口径、效率是否双侧计入。 |
| GRID-001 | error | 1 | 1 | 600 kW | 500 kW | 购电功率 600 kW 超过电网交换上限 500 kW | 降低 grid_buy_kw（增配本地电源/放电）或核对 --grid-import-limit-kw 是否按接入容量正确设置。 |
| BAL-001 | error | 2 | 2 | -400 kW | 0.1 kW | 功率平衡残差 -400 kW（供给缺口），容差 ±0.1 kW | 按 供给(可再生+柴油/其他+购电+放电) = 需求(负荷−切负荷+售电+充电+弃电) 配平；检查漏项、符号或单位（MW/kW）。 |
| GRID-003 | error | 2 | 2 | 100 kW | 仅购电或仅售电 | 同一时段同时购电 50 kW 与售电 50 kW | 同一时段只保留购电或售电之一（净交换口径）。 |
| TIME-001 | error | 3 | 3 | 0 h | > 0 | 时长必须为正：0 h | 给出正的 duration_h / duration_min，或同时给出 start 与 end（HH:MM，允许 24:00），或传 --default-dt-h。 |
| BAL-001 | error | 4 | 4 | 200 kW | 0.1 kW | 功率平衡残差 200 kW（供给盈余），容差 ±0.1 kW | 按 供给(可再生+柴油/其他+购电+放电) = 需求(负荷−切负荷+售电+充电+弃电) 配平；检查漏项、符号或单位（MW/kW）。 |
| BATT-002 | error | 4 | 4 | 150 kW | 100 kW | 放电功率 150 kW 超过上限 100 kW | 降低 battery_discharge_kw 或增配其他电源/购电，使其不超过最大放电功率。 |
| BAL-001 | error | 5 | 5 | 50 kW | 0.1 kW | 功率平衡残差 50 kW（供给盈余），容差 ±0.1 kW | 按 供给(可再生+柴油/其他+购电+放电) = 需求(负荷−切负荷+售电+充电+弃电) 配平；检查漏项、符号或单位（MW/kW）。 |
| GRID-002 | error | 5 | 5 | 350 kW | 300 kW | 售电功率 350 kW 超过电网交换上限 300 kW | 降低 grid_sell_kw（增加充电/负荷或弃电）或核对 --grid-export-limit-kw。 |

## 逐时段结果

| 时段 | 行号 | 时长 h | 负荷 kW | 可再生 kW | 购/售电 kW | 充/放电 kW | 平衡残差 kW | 期初 SOC % | 期末 SOC % | 声明 SOC % |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 1 | 1 | 500 | 200 | 600/0 | 150/0 | 150 | 50 | 64.25 | 60 |
| 2 | 2 | 1 | 600 | 100 | 50/50 | 0/100 | -400 | 64.25 | 53.7237 | - |
| 3 | 3 | - | 400 | 0 | 400/0 | 0/0 | 0 | - | - | - |
| 4 | 4 | 1 | 300 | 250 | 100/0 | 0/150 | 200 | - | - | - |
| 5 | 5 | 1 | 100 | 500 | 0/350 | 0/0 | 50 | - | - | - |

## 未评估项

- `reserve`：未提供备用容量要求（--reserve-discharge-kw / --reserve-charge-kw / --reserve-soc-kwh 或 --reserve-profile）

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
| grid_export_limit_kw | 300 |
| grid_import_limit_kw | 500 |
| max_charge_kw | 100 |
| max_discharge_kw | 100 |
| reserve_basis | end |
| reserve_charge_kw | None |
| reserve_discharge_kw | None |
| reserve_horizon_h | 1 |
| reserve_profile | None |
| reserve_soc_kwh | None |
| soc_end_pct | None |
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
