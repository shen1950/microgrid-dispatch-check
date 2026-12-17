---
name: microgrid-dispatch-check
description: "对微电网/园区/储能的调度计划（CSV 或 JSON 逐时段功率与 SOC）做离网/并网约束核查：检查逐时段功率平衡残差、SOC 上下限与能量递推、充放电功率上限与同时充放、电网购售电上限与同时购售、弃电/切负荷非负与记录、放电/充电/SOC 备用容量、时间步长与缺时段、末段或循环 SOC 条件，输出中文问题清单与 JSON/Markdown 报告及退出码；当用户要求核查储能调度计划、检查充放电安排是否可行、校验功率平衡或 SOC 越限、检查备用容量是否满足时使用。不用于替代 EMS 实时控制、继电保护整定或安全稳定校核，不用于经济调度优化求解、电池老化/热管理仿真，也不负责从零生成调度计划。"
---

# 微电网/储能调度方案核查（microgrid-dispatch-check）

对给定的微电网/储能调度计划做**离线约束核查**：逐时段检查功率平衡、SOC、充放电功率、电网交换、备用容量、时间与末段条件，输出带规则编号的中文违规清单、逐时段结果表格、JSON 与 Markdown 报告，并用退出码区分"通过 / 不通过 / 输入错误"。

> 纯 Python 3 标准库，零第三方依赖；只读输入文件，不修改原始计划。
> 脚本与参考文件路径均相对本 Skill 目录（下文记作 `<skill_dir>`，即本 `SKILL.md` 所在目录）解析。
> **本 Skill 是约束核查工具，不是 EMS，也不是调度优化器。** 核查通过不代表方案在经济性或安全稳定上最优。

## 何时用 / 何时不用

| 场景 | 是否使用 |
|---|---|
| "帮我核查这份储能调度计划/充放电安排有没有越限" | 使用 |
| "检查功率是否平衡、SOC 是否在 10%–90% 内、充放电功率是否超限" | 使用 |
| "检查备用容量是否满足（放电备用/充电备用/SOC 储备）" | 使用 |
| "检查电网购售电是否超过交换上限、有没有同时购售电" | 使用 |
| "检查弃光/切负荷是否非负、时长是否合法、有没有缺时段" | 使用 |
| "末段 SOC 是否回到目标值 / 循环调度是否回到初值" | 使用 |
| 从零生成/优化一份调度计划、做经济调度或启发式寻优 | 不使用（本 Skill 只核查已有计划） |
| 替代 EMS 实时控制、AGC/一次调频、继电保护整定、安全稳定校核 | 不使用（需专业仿真与现场规程） |
| 电池老化、热管理、寿命衰减、PCS 开关级仿真 | 不使用 |
| 非 CSV/JSON 数据（Excel、数据库、图片）且未导出 | 不使用（请先导出为 CSV/JSON） |

## 工作流

### 1. 确认输入与参数

先确认（用户已说明就直接继续，不要反问；不明确时按下方默认口径并在回复里声明假设）：

- **调度计划文件**：CSV 或 JSON（字段见第 3 节与 `references/dispatch-plan-template.md`）；
- **储能参数**：`--capacity-kwh` 容量、`--soc-min/--soc-max` 上下限（默认 10/90%）、`--soc-init` 初始 SOC、`--max-charge-kw/--max-discharge-kw` 功率上限、`--eta-charge/--eta-discharge`（默认各 0.95）；
- **电网交换上限**：`--grid-import-limit-kw`、`--grid-export-limit-kw`（计划用 MW 时先 ×1000）；
- **备用要求**（可选）：`--reserve-discharge-kw`、`--reserve-charge-kw`、`--reserve-soc-kwh`，配合 `--reserve-horizon-h`（默认 1 h）与 `--reserve-basis end|start`；
- **末段条件**（可选）：`--soc-end` + `--soc-end-tol`，或 `--cyclic`；
- **同时充放**：默认视为违规（`BATT-003`）；研究模型允许时加 `--allow-simultaneous-charge-discharge`。

### 2. 运行核查脚本

```bash
# 基本用法（默认输出 Markdown 报告到 stdout）
python3 scripts/dispatch_check.py plan.json --capacity-kwh 1000 --soc-init 50 \
  --max-charge-kw 300 --max-discharge-kw 300 --eta-charge 0.95 --eta-discharge 0.95 \
  --grid-import-limit-kw 800 --grid-export-limit-kw 500

# 完整参数 + JSON 与 Markdown 落盘
python3 scripts/dispatch_check.py plan.csv \
  --capacity-kwh 1000 --soc-min 10 --soc-max 90 --soc-init 50 \
  --max-charge-kw 300 --max-discharge-kw 300 \
  --eta-charge 0.95 --eta-discharge 0.95 \
  --grid-import-limit-kw 800 --grid-export-limit-kw 500 \
  --reserve-discharge-kw 50 --reserve-charge-kw 50 --reserve-soc-kwh 50 \
  --soc-end 57.45 --soc-end-tol 0.5 \
  --json --out-json report.json --out-md report.md
```

常用开关：

| 参数 | 作用 |
|---|---|
| `--json` / `--out-json PATH` / `--out-md PATH` | stdout 输出 JSON / 写 JSON 报告 / 写 Markdown 报告 |
| `--quiet` | 不向 stdout 打印（仍写 `--out-*` 并按结果返回退出码） |
| `--fail-on error\|warn\|info\|never` | 退出码阈值，默认 `error`；`never` 恒返回 0 |
| `--format csv\|json` | 强制输入格式（默认按扩展名或内容首字符判断） |
| `--default-dt-h H` | 输入未给时长时的默认时段时长（h） |
| `--eff-mode both\|charge\|discharge\|none` | 效率加在双侧（默认）/仅充电侧/仅放电侧/不计效率 |
| `--reserve-profile PATH` | 逐时段备用要求文件（覆盖全局备用要求） |
| `--allow-simultaneous-charge-discharge` | 允许同段同时充放（默认报 `BATT-003`） |
| `--soc-tol-pct PP` | 声明 SOC 与递推 SOC 的允许偏差，默认 0.5 个百分点 |
| `--balance-tol-kw KW` / `--balance-tol-rel FRAC` | 功率平衡绝对/相对容差（默认 0.1 kW / 0） |

退出码：`0` 通过（未触发 `--fail-on` 阈值）；`1` 存在达到阈值的违规；`2` 输入/参数/输出错误（stderr 中文以 `输入错误：` 或 `参数错误：` 开头）。

### 3. 解读结果

- 先看报告开头 **结论** 与 **违规/告警** 计数、最严重程度（`error` / `warn` / `none`）；
- 逐条看 **违规明细** 表：`规则 | 严重度 | 时段 | 行号 | 实际值 | 限值 | 说明 | 建议`；JSON 中每条 finding 还带 `field`、`unit`、`actual`、`limit`、`suggestion`；
- 再看 **逐时段结果**（时长、负荷、可再生、购/售电、充/放电、平衡残差、期初/期末/声明 SOC）定位问题时段；
- 必须查看 **未评估项**（`not_evaluated`）：缺参数导致的未检查项会明确列出，"零违规"不等于"所有约束都检查过"；
- 弃电/切负荷记录在 Markdown 的 **弃电/切负荷记录** 与 JSON 的 `events[]`，汇总里有 `total_curtailment_kwh`、`total_load_shed_kwh`。

对每条违规按 `suggestion` 修正计划后**重跑脚本**，直到 `verdict` 为 `pass`（或剩余项均为可解释的 `warn`）。不要把 `--fail-on never` 或放大容差当作"通过"来掩盖真实违规——若确需放宽容差，应在回复中说明理由与数值。

### 4. 规则速查

| 规则 | 严重度 | 含义 |
|---|---|---|
| `DATA-001` | error | 字段缺失/非数值（必需 `load_kw` 与有效时长） |
| `TIME-001/002/003` | error / warn / warn | 时长非法或无法确定；单段 > 24 h；起止时间与时长不一致或相邻不连续 |
| `PERIOD-001/002/003` | error | 缺时段；时段号重复/非法；时段号乱序 |
| `NEG-001` / `NEG-002` | error | 负荷为负；其他功率字段为负 |
| `CURT-001` / `CURT-002` | error / warn | 弃电为负；弃电超过当期光伏+风电 |
| `SHED-001` / `SHED-002` | error / warn | 切负荷为负；切负荷超过当期负荷 |
| `BAL-001` | error | 功率平衡残差超容差 |
| `BATT-001/002/003` | error | 充电超上限；放电超上限；同时充放（未允许时） |
| `SOC-001/002/003` | error | 递推（或声明）SOC 超上限 / 低于下限；初始 SOC 越界 |
| `SOC-004` | error | 声明 SOC 与递推期末 SOC 不一致（能量守恒/回显校验） |
| `SOC-005/006` | error | 末时段 SOC 不满足目标；循环调度末时段未回到初值 |
| `GRID-001/002/003` | error | 购电超限；售电超限；同时购电与售电 |
| `RES-001/002/003` | error | 放电备用不足；充电备用不足；SOC 能量储备不足 |

每条规则的触发条件、示例与误报风险详见 `references/rules.md`。

## 口径与公式摘要

- **功率平衡**：`残差 = (pv + wind + diesel + other + grid_buy + battery_discharge) − (load − load_shed + grid_sell + battery_charge + curtail)`；`|残差| ≤ max(--balance-tol-kw, --balance-tol-rel × max(供给, 需求))`。
- **SOC 递推**（默认 `eff_mode=both`）：`ΔE = (η_c·P_ch − P_dis/η_d)·Δt`，`SOC_t = SOC_{t−1} + 100·ΔE/C`。`P_ch/P_dis` 为母线侧功率；充电在充电侧乘 `η_c`，放电在放电侧除 `η_d`。若计划只在充电侧或放电侧计效率，用 `--eff-mode charge|discharge` 或把另一侧 `--eta-*` 设为 1。
- **SOC 回显**：输入 `soc_pct`/`soc` 按**时段末** SOC 解释，与递推值差超过 `--soc-tol-pct` 报 `SOC-004`。
- **备用能力**（取值口径 `--reserve-basis end` 默认取期末 SOC，`start` 取期初；持续 `H = --reserve-horizon-h` 小时）：
  - 放电备用 `P_cap = min(P_dis_max, E_usable·η_d/H)`，`E_usable = max(0, (SOC−SOC_min)/100·C)`；
  - 充电备用 `P_cap = min(P_ch_max, E_headroom/(η_c·H))`，`E_headroom = max(0, (SOC_max−SOC)/100·C)`；
  - SOC 储备 `= E_usable（kWh）`。
  - 逐时段不同要求用 `--reserve-profile`；单位 kW/kWh，MW 需 ×1000。
- **末段/循环**：`--soc-end ± --soc-end-tol`；`--cyclic` 要求末时段 SOC 回到 `--soc-init`（容差 `--cyclic-tol`，默认同 `--soc-end-tol`）。
- 单位统一为 **kW / kWh / h**，SOC 为 **0–100 百分数**。完整推导与 4 时段算例见 `references/formulas.md`。

## 输入格式速览

CSV 表头示例（`load_kw` 必需，`period` 与时长条件必需，其余可选）：

```csv
period,duration_h,load_kw,pv_kw,wind_kw,diesel_kw,other_kw,grid_buy_kw,grid_sell_kw,battery_charge_kw,battery_discharge_kw,curtail_kw,load_shed_kw,soc_pct
```

JSON 为 `{"periods": [{...}]}` 或直接数组 `[...]`，字段名同 CSV 列名。列/字段定义、备用 profile 格式、24 h 典型模板与常见输入错误见 `references/dispatch-plan-template.md`。

## 限制与免责声明

- 本 Skill 仅做**基于给定参数与输入数据的代数约束核查**；不做潮流/电压/频率稳定、短路容量、保护配合、谐波与电能质量校核，也不替代 EMS 实时控制与现场运行规程。
- SOC 递推、效率、备用能力的口径由命令行参数决定；参数是否与设备的真实铭牌/并网协议一致需使用者核对。
- 声明 SOC 缺失、容量/初值缺失、未给功率上限或电网上限时，对应检查会被跳过并列入 `not_evaluated`，不会被当作通过依据。
- 弃电/切负荷、同时充放等是否可接受属于运行策略问题，脚本只按规则给出 error/warn 与建议，最终取舍由工程师判断。
- 输入数据的小数位数与单位换算可能造成边界尾差，请参考 `references/rules.md` 的误报风险一节合理设置容差。

## 资源文件

- `scripts/dispatch_check.py`：统一 CLI 核查脚本（纯标准库；`scripts/README.md` 为脚本说明）；
- `references/formulas.md`：符号、公式、效率模式、备用定义、汇总口径与算例；
- `references/rules.md`：完整规则表、未评估项、误报风险与退出码；
- `references/dispatch-plan-template.md`：CSV/JSON 字段字典、合法示例、备用 profile 模板与 24 h 调度模板；
- `tests/test_dispatch_check.py`：标准库 unittest 测试（73 个用例）。

## 自检

```bash
python3 -m unittest discover -s tests -v
python3 scripts/dispatch_check.py --help
```
