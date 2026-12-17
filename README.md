# microgrid-dispatch-check

微电网 / 储能调度方案约束核查 Skill：给一份逐时段的调度计划（CSV 或 JSON），检查功率平衡、SOC 上下限与能量递推、充放电功率上限与同时充放、电网购售电上限与同时购售、弃电/切负荷非负与记录、备用容量、时间步长与缺时段、末段/循环 SOC 条件，输出中文违规清单、逐时段结果与 JSON/Markdown 报告，并用退出码区分通过/不通过/输入错误。

- 纯 Python 3 标准库（Python ≥ 3.8），零第三方依赖，不联网、只读输入；
- 每条违规带规则编号、严重度、时段/行号、涉及字段、实际值、限值、中文说明与修复建议；
- 所有口径（SOC 递推、效率加在哪一侧、备用定义与取时点）都显式可配，并写入报告。

## 目录结构

```
microgrid-dispatch-check/
├── SKILL.md                              # 玻尔/Agent Skill 入口（frontmatter: name + description）
├── README.md                             # 本文件
├── LICENSE                               # MIT
├── scripts/
│   ├── dispatch_check.py                 # 统一 CLI 核查脚本
│   └── README.md                         # 脚本用法摘要
├── references/
│   ├── formulas.md                       # 符号、公式、效率模式、备用定义、算例
│   ├── rules.md                          # 规则表、未评估项、误报风险、退出码
│   └── dispatch-plan-template.md         # 输入字段字典、合法示例、备用 profile、24h 模板
├── tests/
│   └── test_dispatch_check.py            # 标准库 unittest（73 个用例）
└── output/                               # 示例报告（合法方案 / 违规方案）
```

## 快速开始

```bash
# 合法 4 时段示例（零违规、退出码 0）
python3 scripts/dispatch_check.py output/example_valid.json \
  --capacity-kwh 1000 --soc-min 10 --soc-max 90 --soc-init 50 \
  --max-charge-kw 300 --max-discharge-kw 300 \
  --eta-charge 0.95 --eta-discharge 0.95 \
  --grid-import-limit-kw 800 --grid-export-limit-kw 500 \
  --reserve-discharge-kw 50 --reserve-charge-kw 50 --reserve-soc-kwh 50 \
  --soc-end 57.45 --soc-end-tol 0.5

# 违规示例（多种违规，退出码 1）
python3 scripts/dispatch_check.py output/example_violations.json \
  --capacity-kwh 1000 --soc-min 10 --soc-max 90 --soc-init 85 \
  --max-charge-kw 100 --max-discharge-kw 100 \
  --grid-import-limit-kw 500 --grid-export-limit-kw 300

# JSON 报告落盘 + 静默
python3 scripts/dispatch_check.py plan.csv --json --out-json report.json --quiet
```

Windows 下用 `py -3` 代替 `python3`。

## 输入

CSV（首行表头）或 JSON（`{"periods": [...]}` 或数组）。字段名与单位如下（功率 kW、电量 kWh、时长 h、SOC 为 0–100 百分数）：

| 字段 | 必填 | 说明 |
|---|---|---|
| `period` | 否 | 时段号，从 1 起连续递增不重复；省略按行序自动编号 |
| `start` / `end` | 否 | `HH:MM[:SS]`，`end` 可写 `24:00`；可单独用于推算时长并做连续性检查 |
| `duration_h` / `duration_min` | 条件 | 时段时长（小时 / 分钟），或由 `start+end`、`--default-dt-h` 给出 |
| `load_kw` | **是** | 负荷功率 |
| `pv_kw` / `wind_kw` | 否 | 光伏 / 风电可发功率 |
| `diesel_kw` / `other_kw` | 否 | 柴油机 / 其他电源功率 |
| `grid_buy_kw` / `grid_sell_kw` | 否 | 电网购电 / 售电功率 |
| `battery_charge_kw` / `battery_discharge_kw` | 否 | 储能充电 / 放电功率（母线侧） |
| `curtail_kw` / `load_shed_kw` | 否 | 弃电 / 切负荷功率 |
| `soc_pct`（别名 `soc`） | 否 | 时段末 SOC 声明值，用于与递推结果对照 |

缺省的可选字段按 0 处理。字段字典、合法示例、逐时段备用要求文件格式（`--reserve-profile`）与 24 h 典型模板见 [references/dispatch-plan-template.md](references/dispatch-plan-template.md)。

## 主要参数

| 参数 | 默认 | 说明 |
|---|---|---|
| `--capacity-kwh C` | 无 | 储能额定容量；与 `--soc-init` 同时给出才递推 SOC |
| `--soc-min` / `--soc-max` | 10 / 90 | SOC 运行上下限（%） |
| `--soc-init` | 无 | 初始 SOC（%，第 1 时段开始前） |
| `--max-charge-kw` / `--max-discharge-kw` | 无 | 最大充/放电功率（kW） |
| `--eta-charge` / `--eta-discharge` | 0.95 / 0.95 | 充/放电效率，取值 (0, 1] |
| `--eff-mode` | `both` | 效率口径：`both` 充乘 η_c、放除 η_d；`charge` 仅充电计；`discharge` 仅放电计；`none` 不计 |
| `--soc-tol-pct` | 0.5 | 声明 SOC 与递推 SOC 的允许偏差（百分点） |
| `--soc-end` / `--soc-end-tol` | 无 / 0.5 | 末时段 SOC 目标与允许偏差 |
| `--cyclic` / `--cyclic-tol` | 关 / 同 `--soc-end-tol` | 循环调度：末时段 SOC 回到初始 SOC |
| `--allow-simultaneous-charge-discharge` | 关 | 允许同段同时充放（默认报 `BATT-003`） |
| `--grid-import-limit-kw` / `--grid-export-limit-kw` | 无 | 电网购电 / 售电功率上限 |
| `--balance-tol-kw` / `--balance-tol-rel` | 0.1 / 0 | 功率平衡绝对容差（kW）/ 相对容差（占当期供给或需求较大者的比例） |
| `--reserve-discharge-kw` / `--reserve-charge-kw` / `--reserve-soc-kwh` | 无 | 放电备用（kW）/ 充电备用（kW）/ SOC 能量储备（kWh）要求 |
| `--reserve-horizon-h` | 1.0 | 备用持续时长（h） |
| `--reserve-basis` | `end` | 备用能力取值口径：`end` 期末 SOC / `start` 期初 SOC |
| `--reserve-profile PATH` | 无 | 逐时段备用要求 CSV/JSON（优先于全局备用要求） |
| `--default-dt-h` | 无 | 输入未给时长时的默认时长（h） |
| `--json` / `--out-json PATH` / `--out-md PATH` / `--quiet` | - | 输出控制 |
| `--fail-on` | `error` | 退出码阈值：`error` / `warn` / `info` / `never` |

## 规则一览

| 规则 | 严重度 | 内容 |
|---|---|---|
| `DATA-001` | error | 字段缺失或非数值（`load_kw`、可选功率字段、`soc_pct`） |
| `TIME-001/002/003` | error/warn/warn | 时长非法或无法确定；单段 > 24 h；起止时间与时长不一致 / 相邻不连续 |
| `PERIOD-001/002/003` | error | 缺时段；时段号重复/非法；时段号未递增 |
| `NEG-001/002` | error | 负荷为负；其他功率字段为负 |
| `CURT-001/002` | error/warn | 弃电为负；弃电超过光伏+风电 |
| `SHED-001/002` | error/warn | 切负荷为负；切负荷超过负荷 |
| `BAL-001` | error | 功率平衡残差超容差 |
| `BATT-001/002/003` | error | 充电超上限；放电超上限；同时充放 |
| `SOC-001/002/003` | error | SOC 超上限；低于下限；初始 SOC 越界 |
| `SOC-004` | error | 声明 SOC 与递推期末 SOC 不一致（能量守恒/回显校验） |
| `SOC-005/006` | error | 末时段 SOC 不满足目标；循环调度未回到初值 |
| `GRID-001/002/003` | error | 购电超限；售电超限；同时购电与售电 |
| `RES-001/002/003` | error | 放电备用不足；充电备用不足；SOC 能量储备不足 |

公式与触发条件详见 [references/formulas.md](references/formulas.md) 与 [references/rules.md](references/rules.md)。

## 口径摘要

- **功率平衡**：`残差 = (pv + wind + diesel + other + grid_buy + discharge) − (load − load_shed + grid_sell + charge + curtail)`，`|残差| ≤ max(balance_tol_kw, balance_tol_rel × max(供给, 需求))`。
- **SOC 递推（默认 `both`）**：`ΔE = (η_c·P_ch − P_dis/η_d)·Δt`，`SOC_t = SOC_{t−1} + 100·ΔE/C`；`P_ch/P_dis` 为母线侧功率。只在单侧计效率时用 `--eff-mode charge|discharge` 或把另一侧效率设为 1。
- **SOC 回显**：输入 `soc_pct`/`soc` 按时段末值解释，与递推值之差超过 `--soc-tol-pct` 报 `SOC-004`。
- **备用能力**（`--reserve-basis end|start`，持续 `H` 小时）：
  - 放电备用 `min(P_dis_max, E_usable·η_d/H)`，`E_usable = max(0, (SOC − SOC_min)/100·C)`；
  - 充电备用 `min(P_ch_max, E_headroom/(η_c·H))`，`E_headroom = max(0, (SOC_max − SOC)/100·C)`；
  - SOC 储备 `= E_usable`。
- **未评估项**：缺容量/初值/上限/备用要求或末段条件无法递推时写入 `not_evaluated`，不伪造通过。

## 输出与退出码

- stdout 默认输出 Markdown 报告；`--json` 改为输出 JSON。`--out-json` / `--out-md` 可同时落盘，`--quiet` 抑制 stdout。
- JSON 顶层字段：`tool`、`version`、`generated_at`、`input`、`parameters`、`summary`、`findings`、`events`、`periods`、`not_evaluated`、`assumptions`、`disclaimer`、`fail_on`、`failed`、`verdict`。
- 退出码：`0` 通过；`1` 存在达到 `--fail-on` 阈值的违规；`2` 输入/参数/输出错误（stderr 中文 `输入错误：` / `参数错误：`）。

## 测试与体检

```bash
py -3 -m unittest discover -s tests -v      # 73 tests OK
py -3 ../scix-skill-lint/scripts/skill_lint.py . --fail-on error
```

## 限制

- 仅做离线代数约束核查，不替代 EMS 实时控制、继电保护整定、安全稳定校核与现场运行规程；
- 不包含潮流/电压/频率稳定、谐波、电池老化与热管理；
- 不生成或优化调度计划，只核查给定计划；
- 输入单位统一为 kW / kWh / h，SOC 为 0–100 百分数（MW 需 ×1000，0–1 小数需 ×100）。

## 许可

MIT，见 [LICENSE](LICENSE)。
