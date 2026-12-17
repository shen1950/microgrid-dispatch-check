# 口径、公式与符号约定（microgrid-dispatch-check）

> 本文件定义 `scripts/dispatch_check.py` 使用的全部数学口径。报告里的每条判定都按这里的公式计算；如果您的计划采用不同口径（例如功率符号、SOC 取值时点、效率记在哪一侧），请按本文件"口径切换"一节调整参数后再核查。

## 1. 符号与单位

| 符号 | 含义 | 单位 |
|---|---|---|
| `t` | 时段序号（1..N，按输入顺序） | - |
| `Δt_t` | 第 t 时段时长 | h |
| `C` | 储能额定容量 `--capacity-kwh` | kWh |
| `SOC` | 荷电状态，0–100 | %（百分点） |
| `SOC_min / SOC_max` | 运行上下限 `--soc-min / --soc-max` | % |
| `SOC_init` | 初始 SOC `--soc-init`（第 1 时段开始前） | % |
| `η_c / η_d` | 充电效率 `--eta-charge` / 放电效率 `--eta-discharge`，取值 (0, 1] | - |
| `P_load` | 负荷 `load_kw` | kW |
| `P_pv / P_wind` | 光伏 / 风电可发功率 `pv_kw` / `wind_kw` | kW |
| `P_diesel / P_other` | 柴油机 / 其他电源 `diesel_kw` / `other_kw` | kW |
| `P_buy / P_sell` | 电网购电 / 售电 `grid_buy_kw` / `grid_sell_kw` | kW |
| `P_ch / P_dis` | 储能充电 / 放电功率（母线侧）`battery_charge_kw` / `battery_discharge_kw` | kW |
| `P_curtail` | 弃电（弃光/弃风）`curtail_kw` | kW |
| `P_shed` | 切负荷 `load_shed_kw` | kW |
| `H` | 备用持续时长 `--reserve-horizon-h` | h |
| `T_bal` | 功率平衡容差 | kW |

**单位统一**：脚本全部使用 kW / kWh / h。若原始计划以 MW 给出，请先乘以 1000 换算成 kW；备用要求写的是 MW 时同样乘 1000 后传给 `--reserve-*-kw`。若计划以分钟给出时长，可用 `duration_min` 列或 `--default-dt-h`。

## 2. 功率平衡

每个时段按"供给 = 需求"判定：

```
供给 supply_t = P_pv + P_wind + P_diesel + P_other + P_buy + P_dis
需求 demand_t = (P_load − P_shed) + P_sell + P_ch + P_curtail
残差 R_t      = supply_t − demand_t
```

- 切负荷 `P_shed` 视为被切除、未实际供电的负荷，因此从需求中扣除（实际供电负荷 = `P_load − P_shed`）。
- 弃电 `P_curtail` 视为被丢弃的可再生发电量，计入需求侧消耗项，使平衡闭合。
- 通过条件：`|R_t| ≤ max(T_bal, --balance-tol-rel × max(|supply_t|, |demand_t|, 1e-9))`。
- `R_t > 0` 表示供给盈余（多发的电没有去处），`R_t < 0` 表示供给缺口（少发了电）。
- 默认 `T_bal = 0.1 kW`；数据四舍五入到 0.1 kW 或 MW 换算到 kW 后存在尾差时，可适当放大 `--balance-tol-kw`，或用 `--balance-tol-rel 0.001` 表示 0.1% 相对容差。

## 3. SOC 递推与能量守恒

### 3.1 递推公式

令 `ΔE_t` 为第 t 时段电池本体的净能量变化（kWh，充电为正）：

| `--eff-mode` | `ΔE_t` 公式 | 物理含义 |
|---|---|---|
| `both`（默认） | `(η_c · P_ch − P_dis / η_d) · Δt` | 充电在充电侧乘 `η_c`，放电在放电侧除 `η_d`（母线到电池、电池到母线各计一次损耗） |
| `charge` | `(η_c · P_ch − P_dis) · Δt` | 只在充电侧计效率，放电按 1:1 |
| `discharge` | `(P_ch − P_dis / η_d) · Δt` | 只在放电侧计效率，充电按 1:1 |
| `none` | `(P_ch − P_dis) · Δt` | 两侧都不计效率 |

```
SOC_t = SOC_{t−1} + 100 · ΔE_t / C
```

- `SOC_t` 是第 t 时段**结束**时的 SOC；`SOC_0 = --soc-init`。
- `P_ch`、`P_dis` 按**母线侧（AC 侧）功率**理解：要用母线 100 kW 充电，电池本体只增加 `η_c·100 kWh`；要从电池取 100 kW 到母线，电池本体减少 `100/η_d kWh`。
- 如果您的计划把储能功率定义为**电池直流侧功率**，请用 `--eff-mode charge`（充电功率按直流侧、效率只在充电侧）或把 `--eta-discharge` 设为 1，避免重复扣效率。
- 递推需要同时提供 `--capacity-kwh` 与 `--soc-init`，且每个时段时长有效。任一环缺失时，脚本不再递推后续时段的 SOC，并在"未评估项"里说明。

### 3.2 SOC 回显校验（能量守恒）

输入中的 `soc_pct`（或 `soc`）列按**时段末 SOC** 解释。当递推可用时，脚本逐时段比较：

```
|soc_pct_t − SOC_t| ≤ --soc-tol-pct（默认 0.5 个百分点）
```

超出容差报 `SOC-004`。一致说明输入的 SOC 曲线与"容量 + 效率 + 充放电功率 + 时长"相互自洽；不一致通常是容量/效率/时长口径之一填错，或 `soc_pct` 实际记录的是时段初值。

若没有 `--capacity-kwh` 或 `--soc-init`，脚本退化为直接用 `soc_pct` 列做 `SOC_min ≤ soc ≤ SOC_max` 检查，并在"未评估项"中列明未做递推与回显校验。

### 3.3 SOC 上下限

- 递推可用时：检查每个时段末的 `SOC_t`（含初始 SOC `SOC_0` 的 `SOC-003` 检查）。
- 递推不可用时：检查声明的 `soc_pct` / `soc`。
- 与边界恰好相等（浮点容差 `1e-6` 个百分点）**不判违规**。
- 声明 SOC 超出 0–100% 的物理范围也会被报告。

### 3.4 末段与循环结束条件

| 参数 | 判定 | 规则 |
|---|---|---|
| `--soc-end PCT --soc-end-tol PP` | `|SOC_N − PCT| ≤ PP`（默认 PP = 0.5） | `SOC-005` |
| `--cyclic`（+ 可选 `--cyclic-tol PP`） | `|SOC_N − SOC_init| ≤ tol`（默认 tol 同 `--soc-end-tol`） | `SOC-006` |

两者可同时给：此时两个条件分别检查。无法递推 `SOC_N` 时列进"未评估项"，不报违规。

## 4. 储能与电网约束

- **充电上限**：`P_ch ≤ --max-charge-kw`（相对容差 `1e-9`，绝对容差 `1e-6 kW`，下同）。
- **放电上限**：`P_dis ≤ --max-discharge-kw`。
- **同时充放**：`P_ch > 1e-6` 且 `P_dis > 1e-6` 视为同时充放；默认报 `BATT-003`。若研究场景确实允许（如调频叠加、专用模型口径），加 `--allow-simultaneous-charge-discharge`。
- **电网购电上限**：`P_buy ≤ --grid-import-limit-kw`（`GRID-001`）。
- **电网售电上限**：`P_sell ≤ --grid-export-limit-kw`（`GRID-002`）。
- **同时购售电**：`P_buy > 1e-6` 且 `P_sell > 1e-6` 报 `GRID-003`（无开关，按净交换口径视为方案缺陷）。
- **负值**：负荷 `< 0` 报 `NEG-001`；`pv/wind/diesel/other/grid_buy/grid_sell/battery_charge/battery_discharge` 任一 `< 0` 报 `NEG-002`；`curtail < 0` 报 `CURT-001`；`load_shed < 0` 报 `SHED-001`。
- **弃电/切负荷口径**：`P_curtail` 不应超过当期光伏+风电可发功率（超出报 warn `CURT-002`）；`P_shed` 不应超过当期负荷（超出报 warn `SHED-002`）。任何正的弃电/切负荷都会逐时段写入 `events`，并按电量计入汇总 `total_curtailment_kwh` / `total_load_shed_kwh`，不会被静默忽略。

## 5. 备用容量定义（可配）

备用能力按"时段末（或时段初）SOC 仍能满足继续放电/充电 `H` 小时"定义：

设取值口径的 SOC 为 `SOC_b`（`--reserve-basis end` 时 `SOC_b = SOC_t`，`start` 时 `SOC_b = SOC_{t−1}`）：

```
可用可放电能量   E_usable   = max(0, (SOC_b − SOC_min) / 100 · C)      [kWh]
可用可充电空间   E_headroom = max(0, (SOC_max − SOC_b) / 100 · C)      [kWh]

放电备用能力     P_dis_cap  = min(P_dis_max, E_usable · η_d / H)        [kW]
充电备用能力     P_ch_cap   = min(P_ch_max, E_headroom / (η_c · H))     [kW]
SOC 能量储备     E_soc_cap  = E_usable                                   [kWh]
```

- 未提供 `--max-charge-kw` / `--max-discharge-kw` 时，对应备用能力只按能量约束计算（不封顶），报告中会在"未评估项"里提示功率上限未检查。
- 判定：`P_dis_cap ≥ 要求`、`P_ch_cap ≥ 要求`、`E_soc_cap ≥ 要求`（要求为 0 或缺省时不检查该项），不满足分别报 `RES-001`、`RES-002`、`RES-003`。
- 要求来源优先级：`--reserve-profile` 中该时段的字段 > 命令行全局 `--reserve-discharge-kw / --reserve-charge-kw / --reserve-soc-kwh`。未出现在 profile 中的时段沿用全局值；需要某时段不要求备用时，在 profile 里把该字段显式设为 0。
- **可配口径一览**：
  - `--reserve-basis end|start`：期末口径（默认，表示调度执行完后仍留有的备用）或期初口径；
  - `--reserve-horizon-h H`：备用持续时长（默认 1 h），例如要求"能满功率放电 2 小时"就用 2；MW 要求记得换算成 kW；
  - `--reserve-profile FILE`：逐时段不同要求（CSV/JSON 格式见 `references/dispatch-plan-template.md`）；
  - 三个要求参数（功率两项、能量一项）可单独使用，互不依赖。

## 6. 时间与时段编号

- 时长来源优先级：`duration_h` > `duration_min`（分钟/60）> `start`+`end` 推算（`HH:MM[:SS]`，允许 `24:00`）> `--default-dt-h`。
- 时长必须为正；`≤ 0` 或无法确定报 `TIME-001`（error）；`> 24 h` 报 `TIME-002`（warn）。
- 同时给了 `duration_h` 与 `start/end` 时，以 `duration_h` 为准计算能量；二者偏差超过 `1e-6 h` 报 `TIME-003`（warn）。
- 相邻时段都给了 `start/end` 时，检查上一时段 `end` 与下一时段 `start` 是否相等（`end=24:00` 与下时段 `start=00:00` 视为连续）；不等报 `TIME-003`（warn）。
- `period` 列必须是从 1 起连续、递增、不重复的正整数；缺失的编号报 `PERIOD-001`（error），重复或非法报 `PERIOD-002`（error），乱序报 `PERIOD-003`（error）。若输入没有 `period` 列，按行序自动编号 1..N（不看 `start/end` 的实际时刻）。
- 缺值/非数值：`DATA-001`（error），该行跳过数值检查；缺时长的行仍会做功率类检查，但其 SOC 递推链中断。

## 7. 汇总口径

- 电量（kWh）= 功率（kW）× 时长（h），只对字段完整且时长有效的时段累加。
- `total_battery_charge_kwh` / `total_battery_discharge_kwh` 为母线侧电量（`P_ch·Δt`、`P_dis·Δt`），`battery_throughput_kwh` 为两者之和。
- `soc_min_seen_pct` / `soc_max_seen_pct` 统计初始 SOC 与各时段末递推 SOC（不包含仅声明的 SOC）。
- `max_abs_balance_residual_kw` 为所有已检查时段 `|R_t|` 的最大值。

## 8. 算例（与 `tests/test_dispatch_check.py` 中的合法示例一致）

参数：`C=1000 kWh`，`SOC_min=10%`，`SOC_max=90%`，`SOC_init=50%`，`η_c=η_d=0.95`，`eff_mode=both`，`P_ch_max=P_dis_max=300 kW`，购电上限 800 kW，售电上限 500 kW，4 个 1 h 时段：

| 时段 | 负荷 | 光伏 | 风电 | 购电 | 充电 | 放电 | 平衡残差 | 期末 SOC |
|---|---|---|---|---|---|---|---|---|
| 1 | 500 | 200 | 0 | 400 | 100 | 0 | 0 | 50 + 100·(0.95·100)/1000 = **59.5%** |
| 2 | 600 | 400 | 0 | 100 | 0 | 100 | 0 | 59.5 − 100·(100/0.95)/1000 = **48.9737%** |
| 3 | 400 | 200 | 100 | 0 | 0 | 100 | 0 | 48.9737 − 10.5263 = **38.4474%** |
| 4 | 300 | 0 | 0 | 500 | 200 | 0 | 0 | 38.4474 + 100·(0.95·200)/1000 = **57.4474%** |

四个时段残差均为 0、SOC 均在 [10, 90] 内、功率与电网交换均在上限内，合计零违规。
