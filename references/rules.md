# 核查规则表与误报风险（microgrid-dispatch-check）

> 每条违规/告警在 JSON 报告 `findings[]` 中带字段：`rule_id`、`severity`、`period`（时段号，0 表示初值/全局）、`row`（CSV 行号，表头为第 1 行；JSON 为记录序号）、`field`（涉及字段）、`message`（中文说明）、`actual`（实际值）、`limit`（限值/容差/目标值）、`unit`、`suggestion`（修复建议）。
> 严重度：`error` = 违反硬约束；`warn` = 可疑/口径疑点，需人工确认；`info` 预留给未来规则。退出码阈值由 `--fail-on` 控制（默认 `error`）。
> 行号说明：CSV 报告物理行号（首条数据行为 2）；JSON 报告记录序号（首条为 1）。

## 1. 规则表

### 输入完整性

| 规则 | 严重度 | 触发条件 | 涉及字段 | 说明 |
|---|---|---|---|---|
| `DATA-001` | error | 必需字段 `load_kw` 缺失/空/非数值/NaN/Inf；任一可选功率字段或 `soc_pct` 非空但无法解析；`start`/`end` 格式非法以外的数据问题 | 对应字段 | 该行跳过数值检查，其余行继续 |
| `TIME-001` | error | 时长 ≤ 0、时长无法确定（无 `duration_h/duration_min/start+end` 且无 `--default-dt-h`）、`duration_h/duration_min` 非数值、`start/end` 格式非法或 `end ≤ start` | `duration_h`/`start`/`end` | 时长无效会中断后续 SOC 递推链 |
| `TIME-002` | warn | 单时段 `duration_h > 24` | `duration_h` | 常见于单位误填为分钟或跨天聚合 |
| `TIME-003` | warn | `duration_h` 与 `start/end` 推算时长不一致，或相邻时段 `end ≠ 下一段 start`（`24:00` 接 `00:00` 除外） | `duration_h`/`start` | 能量按 `duration_h` 计算 |
| `PERIOD-001` | error | `period` 编号不连续（如 1,2,4 缺 3），按缺失值逐条报告 | `period` | 缺时段在调度计划中通常是漏复制行 |
| `PERIOD-002` | error | `period` 重复、非整数、≤ 0 或无法解析 | `period` | 非法编号的行以记录序号参与后续检查 |
| `PERIOD-003` | error | `period` 未按递增顺序出现 | `period` | 脚本按输入顺序递推 SOC（输入顺序即时间顺序） |

### 负值与数值口径

| 规则 | 严重度 | 触发条件 | 涉及字段 | 说明 |
|---|---|---|---|---|
| `NEG-001` | error | `load_kw < 0` | `load_kw` | 负荷应为非负；倒送请用 `grid_sell_kw` |
| `NEG-002` | error | `pv_kw`、`wind_kw`、`diesel_kw`、`other_kw`、`grid_buy_kw`、`grid_sell_kw`、`battery_charge_kw`、`battery_discharge_kw` 任一 `< -1e-6` | 对应字段 | 方向用成对字段表示，不用负号 |
| `CURT-001` | error | `curtail_kw < 0` | `curtail_kw` | 弃电应为非负 |
| `CURT-002` | warn | `curtail_kw > pv_kw + wind_kw`（且 > 0） | `curtail_kw` | 弃电不可能超过当期可再生可发功率 |
| `SHED-001` | error | `load_shed_kw < 0` | `load_shed_kw` | 切负荷应为非负 |
| `SHED-002` | warn | `load_shed_kw > load_kw` | `load_shed_kw` | 切负荷不可能超过当期负荷 |

### 功率平衡与储能/电网

| 规则 | 严重度 | 触发条件 | 涉及字段 | 说明 |
|---|---|---|---|---|
| `BAL-001` | error | `\|R_t\| > max(balance_tol_kw, balance_tol_rel × max(supply, demand, 1e-9))`，`R = (pv+wind+diesel+other+grid_buy+discharge) − (load−load_shed+grid_sell+charge+curtail)` | `balance` | `actual` 为带符号残差（正=盈余，负=缺口），`limit` 为实际采用的容差 |
| `BATT-001` | error | `battery_charge_kw > max_charge_kw`（超出相对 1e-9 或绝对 1e-6 kW） | `battery_charge_kw` | 需提供 `--max-charge-kw` |
| `BATT-002` | error | `battery_discharge_kw > max_discharge_kw` | `battery_discharge_kw` | 需提供 `--max-discharge-kw` |
| `BATT-003` | error | `battery_charge_kw > 1e-6` 且 `battery_discharge_kw > 1e-6`，且未加 `--allow-simultaneous-charge-discharge` | `battery_charge_kw/battery_discharge_kw` | 同段只应保留充或放之一 |
| `GRID-001` | error | `grid_buy_kw > grid_import_limit_kw` | `grid_buy_kw` | 需提供 `--grid-import-limit-kw` |
| `GRID-002` | error | `grid_sell_kw > grid_export_limit_kw` | `grid_sell_kw` | 需提供 `--grid-export-limit-kw` |
| `GRID-003` | error | `grid_buy_kw > 1e-6` 且 `grid_sell_kw > 1e-6` | `grid_buy_kw/grid_sell_kw` | 净交换口径下不应同时购售 |

### SOC 与效率

| 规则 | 严重度 | 触发条件 | 涉及字段 | 说明 |
|---|---|---|---|---|
| `SOC-001` | error | 递推期末 SOC（或无法递推时的声明 SOC）`> soc_max + 1e-6`；声明 SOC 超出物理范围 100% 时也按此报 | `soc_end_pct`/`soc_pct` | 恰好等于上限不报 |
| `SOC-002` | error | 递推期末 SOC（或声明 SOC）`< soc_min − 1e-6`；声明 SOC < 0 时也按此报 | `soc_end_pct`/`soc_pct` | 恰好等于下限不报 |
| `SOC-003` | error | `--soc-init` 不在 `[soc_min, soc_max]` 内（`period=0`、`row=null`） | `soc_init_pct` | 初始状态越限 |
| `SOC-004` | error | 声明 `soc_pct`/`soc` 与递推期末 SOC 之差 `> --soc-tol-pct`（默认 0.5 个百分点） | `soc_pct` | 能量守恒/回显校验；`actual`=声明值，`limit`=递推值 |
| `SOC-005` | error | 给定 `--soc-end` 时末时段 `\|SOC_N − 目标\| > --soc-end-tol` | `soc_end_pct` | 无法递推时记入未评估项 |
| `SOC-006` | error | `--cyclic` 时末时段 `\|SOC_N − SOC_init\| > --cyclic-tol`（默认同 `--soc-end-tol`） | `soc_end_pct` | 循环调度闭合条件 |

### 备用容量

| 规则 | 严重度 | 触发条件 | 涉及字段 | 说明 |
|---|---|---|---|---|
| `RES-001` | error | 放电备用能力 `min(P_dis_max, E_usable·η_d/H) < 要求` | `reserve_discharge_kw` | 要求来自全局参数或 `--reserve-profile` 该时段值 |
| `RES-002` | error | 充电备用能力 `min(P_ch_max, E_headroom/(η_c·H)) < 要求` | `reserve_charge_kw` | 同上 |
| `RES-003` | error | 可用能量 `E_usable < 要求` | `reserve_soc_kwh` | 同上 |

公式、`--reserve-basis end|start` 与 `--reserve-horizon-h` 的定义见 `references/formulas.md` 第 5 节。要求为 0 或缺省时不检查；完全未提供备用要求时列入"未评估项"。

## 2. 未评估项（not_evaluated）

以下情况不会伪造通过，而是在报告 `not_evaluated[]` 中列明 `check` 与 `reason`：

- `soc_recursion` / `soc_echo`：缺少 `--capacity-kwh` 或 `--soc-init`；
- `end_soc`：给了 `--soc-end` 或 `--cyclic` 但无法递推 `SOC_N`；
- `battery_power_limits`（或单侧 `battery_charge_limit` / `battery_discharge_limit`）：缺少功率上限参数；
- `grid_import_limit` / `grid_export_limit`：缺少电网交换上限参数；
- `reserve`：未提供任何备用要求，或缺少容量/初值无法评估备用。

## 3. 误报风险与复核建议

脚本是"按公式机械核查"，以下情况可能出现**看似违规实为口径差异**，请先核对口径再改方案：

1. **功率平衡尾差（`BAL-001`）**：输入数据四舍五入到 0.1 kW、0.01 MW 或整数 kW 时，残差可能略超默认 0.1 kW。解决：按数据精度调大 `--balance-tol-kw`（如 0.5 或 1）或使用 `--balance-tol-rel 0.001`（0.1%）。注意：容差过大会掩盖真实缺口，建议不超过负荷的 0.5%。
2. **SOC 回显系统性偏差（`SOC-004`）**：最常见原因是 `soc_pct` 列记录的是**时段初** SOC 而非时段末，或计划把效率只记在一侧（如放电功率是电池直流侧）。解决：确认 SOC 时点；用 `--eff-mode charge|discharge|none` 或把未计效率的一侧 `--eta-*` 设为 1；必要时用 `--soc-tol-pct` 放宽以容纳四舍五入（默认 0.5 个百分点）。
3. **SOC 边界恰好贴线（`SOC-001/002`）**：脚本按百分比点 1e-6 容差判断，恰好等于上下限不报；但若输入 SOC 保留位数少（如 48.97 vs 48.9737），递推值可能与声明值差 0.004 而触发 `SOC-004`，这属于声明精度问题，可接受时调 `--soc-tol-pct`。
4. **备用要求全局生效（`RES-001/002/003`）**：`--reserve-discharge-kw` 等全局参数对**每个时段**都生效。若备用要求只在部分时段（如晚高峰、孤岛时段）有要求，请用 `--reserve-profile` 逐时段给值；若要求按"期初仍有备用"考核，用 `--reserve-basis start`；若"满功率可持续 H 小时"不是 1 小时，改 `--reserve-horizon-h`。注意备用要求的单位是 kW/kWh，MW 需 ×1000。
5. **弃电/切负荷字段口径（`CURT-002` / `SHED-002`）**：若 `curtail_kw` 误填为"总发电量"或 `load_shed_kw` 误填为"剩余负荷"，会触发 warn；若方案本身允许在检修时段切负荷，则 `SHED-002` 不会触发（只要 ≤ 负荷），但 `events` 与汇总会如实记录，需在方案说明中解释。
6. **同时充放/同时购售（`BATT-003` / `GRID-003`）**：有些调度模型用"净功率"并允许多设备叠加（如储能调频叠加上调/下调）。若属研究模型而非物理调度，可加 `--allow-simultaneous-charge-discharge`；电网侧同时购售没有开关，建议改写为净交换。
7. **时间连续性告警（`TIME-003`）**：计划故意缺省某些时段（如非连续抽样）或给的是"时段起点"而非起止时刻时会触发；`TIME-003` 仅为 warn，不阻断（默认 `--fail-on error`），确认后可忽略。跨天时段请用 `24:00` 作结束时间，下一段从 `00:00` 开始视为连续。
8. **单时段 > 24 h（`TIME-002`）**：月/周聚合或按"典型日"压缩的时段会触发 warn；若确为小时配置误写成分钟（如 60），应改成 `duration_min` 或除以 60。
9. **声明 SOC 物理范围**：`soc_pct` 常见是 0–1 的小数（如 0.55 表示 55%）。本脚本按 **0–100 百分比**解释，小数写法会被当成 0.55% 触发 `SOC-002`，请先 ×100。
10. **初始 SOC 越界（`SOC-003`）**：若计划明确允许从检修/长期静置后的越界状态启动，脚本仍报 error；请调整 `--soc-init` 到运行区间内，或说明初始 SOC 不在运行限值考核范围。
11. **缺项未评估**：缺少上限/备用参数时脚本不会报违规，只在"未评估项"里注明；看到"零违规"时请同时确认 `not_evaluated` 为空或已理解其含义。

## 4. 严重度与退出码

| `--fail-on` | 退出码 1 条件 | 退出码 0 | 退出码 2 |
|---|---|---|---|
| `error`（默认） | 存在 `error` 级 finding | 无 error（可有 warn） | 输入/参数/输出错误，stderr 以 `输入错误：` 或 `参数错误：` 开头 |
| `warn` | 存在 `warn` 或 `error` | 无 warn/error | 同上 |
| `info` | 任意 finding | 无 finding | 同上 |
| `never` | 恒为 0（仍输出完整报告） | 恒 0 | 同上 |

报告 JSON 的 `verdict`（`pass`/`fail`）与 `failed` 布尔值按同一阈值计算。
