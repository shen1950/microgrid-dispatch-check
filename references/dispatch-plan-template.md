# 输入格式与典型调度计划模板（microgrid-dispatch-check）

## 1. 单位与总约定

- 功率：**kW**；电量：**kWh**；时长：**h**。MW 请 ×1000，分钟请用 `duration_min` 列（脚本会 ÷60）。
- SOC：**0–100 的百分比**（如 55 表示 55%）。若您的数据是 0–1 小数，请先 ×100。
- 所有功率字段**非负**；购/售电、充/放电是成对字段，不要用负号表示方向。
- 首行表头（CSV）或对象键（JSON）不区分大小写；多余列/字段会被忽略。

## 2. CSV 模板

### 2.1 完整表头（所需字段全部列出）

```csv
period,start,end,duration_h,duration_min,load_kw,pv_kw,wind_kw,diesel_kw,other_kw,grid_buy_kw,grid_sell_kw,battery_charge_kw,battery_discharge_kw,curtail_kw,load_shed_kw,soc_pct
```

实际文件不必包含所有列：`load_kw` 必填；`period` 省略时按行序编号 1..N；时长用 `duration_h`、`duration_min`、`start`+`end` 三者之一给出（或命令行 `--default-dt-h`）；其余列缺省或留空按 0 处理；`soc_pct`（或 `soc`）列可省略（省略后不做回显校验与递推边界检查的声明对照）。

### 2.2 字段字典

| 列名 | 必填 | 单位 | 说明 |
|---|---|---|---|
| `period` | 否 | - | 时段编号，应从 1 起连续正整数、递增、不重复；省略则按行序自动编号 |
| `start` / `end` | 否 | `HH:MM[:SS]` | 时段起止时刻；`end` 可写 `24:00`；与 `duration_h` 同时给出时会做一致性校对 |
| `duration_h` | 条件 | h | 时段时长；优先于 `duration_min` 与 `start/end` 推算 |
| `duration_min` | 条件 | min | 分钟时长，脚本 ÷60 转为小时 |
| `load_kw` | **是** | kW | 负荷功率（非负） |
| `pv_kw` / `wind_kw` | 否 | kW | 光伏 / 风电可发功率 |
| `diesel_kw` / `other_kw` | 否 | kW | 柴油机 / 其他电源（燃气、燃料电池等）功率 |
| `grid_buy_kw` / `grid_sell_kw` | 否 | kW | 电网购电 / 售电功率（关口功率，二者同段互斥） |
| `battery_charge_kw` / `battery_discharge_kw` | 否 | kW | 储能充电 / 放电功率（**母线侧**，默认同段互斥） |
| `curtail_kw` | 否 | kW | 弃光/弃风功率；应 ≤ `pv_kw + wind_kw` |
| `load_shed_kw` | 否 | kW | 切负荷功率；应 ≤ `load_kw` |
| `soc_pct`（别名 `soc`） | 否 | % | 时段**末** SOC 声明值；给出 `--capacity-kwh` 与 `--soc-init` 后用于与递推值对照（`SOC-004`） |

### 2.3 合法示例（4 时段，已验证零违规）

```csv
period,start,end,duration_h,load_kw,pv_kw,wind_kw,diesel_kw,other_kw,grid_buy_kw,grid_sell_kw,battery_charge_kw,battery_discharge_kw,curtail_kw,load_shed_kw,soc_pct
1,00:00,01:00,1.0,500,200,0,0,0,400,0,100,0,0,0,59.5
2,01:00,02:00,1.0,600,400,0,0,0,100,0,0,100,0,0,48.9737
3,02:00,03:00,1.0,400,200,100,0,0,0,0,0,100,0,0,38.4474
4,03:00,04:00,1.0,300,0,0,0,0,500,0,200,0,0,0,57.4474
```

配套命令：

```bash
python3 scripts/dispatch_check.py plan.csv \
  --capacity-kwh 1000 --soc-min 10 --soc-max 90 --soc-init 50 \
  --max-charge-kw 300 --max-discharge-kw 300 \
  --eta-charge 0.95 --eta-discharge 0.95 \
  --grid-import-limit-kw 800 --grid-export-limit-kw 500 \
  --reserve-discharge-kw 50 --reserve-charge-kw 50 --reserve-soc-kwh 50 \
  --soc-end 57.45 --soc-end-tol 0.5
```

## 3. JSON 模板

顶层可以是 `{"periods": [...]}`（可带被忽略的 `meta` 等字段），也可以直接是数组 `[...]`。字段名与 CSV 列名一致，数值用 JSON 数字（数字字符串也接受）。

```json
{
  "meta": {"name": "典型日计划", "units": {"power": "kW", "energy": "kWh", "time": "h"}},
  "periods": [
    {
      "period": 1,
      "start": "00:00",
      "end": "01:00",
      "duration_h": 1.0,
      "load_kw": 500,
      "pv_kw": 200,
      "wind_kw": 0,
      "diesel_kw": 0,
      "other_kw": 0,
      "grid_buy_kw": 400,
      "grid_sell_kw": 0,
      "battery_charge_kw": 100,
      "battery_discharge_kw": 0,
      "curtail_kw": 0,
      "load_shed_kw": 0,
      "soc_pct": 59.5
    }
  ]
}
```

### 3.1 最小可行 JSON（无储能/无电网字段，仅平衡与时间检查）

```json
[
  {"period": 1, "duration_h": 1.0, "load_kw": 300, "pv_kw": 500, "curtail_kw": 200},
  {"period": 2, "duration_h": 1.0, "load_kw": 500, "pv_kw": 300, "load_shed_kw": 200}
]
```

该例两时段均平衡、弃电与切负荷不超过上限，会零违规通过，并在汇总中记录 `total_curtailment_kwh = 200`、`total_load_shed_kwh = 200`。

## 4. 逐时段备用要求文件（`--reserve-profile`）

优先级高于命令行全局 `--reserve-discharge-kw / --reserve-charge-kw / --reserve-soc-kwh`；未列出的时段沿用全局值；需某时段免除某要求时在该时段显式写 0。数值单位仍为 kW / kWh。

JSON（数组，或 `period` 为键的对象）：

```json
{
  "periods": [
    {"period": 1, "reserve_discharge_kw": 100, "reserve_charge_kw": 50, "reserve_soc_kwh": 50},
    {"period": 18, "reserve_discharge_kw": 300, "reserve_charge_kw": 0, "reserve_soc_kwh": 150}
  ]
}
```

CSV：

```csv
period,reserve_discharge_kw,reserve_charge_kw,reserve_soc_kwh
1,100,50,50
18,300,0,150
```

## 5. 典型日内调度计划模板（24 × 1 h，骨架）

按"夜间谷段充电、午间/晚峰放电、余电上网、不足购电"的典型储能套利结构填写。下表为**列骨架**，尖括号为需按项目替换的占位（替换后必须满足功率平衡）：

| 时段 | 时长 h | 负荷 kW | 光伏 kW | 风电 kW | 购电 kW | 售电 kW | 充电 kW | 放电 kW | 弃电 kW | 切负荷 kW |
|---|---|---|---|---|---|---|---|---|---|---|
| 1–6（谷段） | 1 | `<load>` | 0 | `<wind>` | `<补足负荷+充电>` | 0 | `<低谷充电功率>` | 0 | 0 | 0 |
| 7–11（早峰） | 1 | `<load>` | `<pv>` | `<wind>` | `<缺口>` | 0 | 0 | `<放电功率>` | 0 | 0 |
| 12–15（午间光伏） | 1 | `<load>` | `<pv>` | `<wind>` | 0 | `<余电上网，≤售电上限>` | `<消纳充电>` | 0 | `<吸收不了的部分>` | 0 |
| 16–21（晚峰） | 1 | `<load>` | `<pv>` | `<wind>` | `<缺口>` | 0 | 0 | `<放电功率>` | 0 | 0 |
| 22–24（夜间） | 1 | `<load>` | 0 | `<wind>` | `<补足负荷+充电>` | 0 | `<低谷充电功率>` | 0 | 0 | 0 |

填表与核查顺序建议：

1. 先填负荷、光伏、风电与必保的柴油/其他电源；
2. 按储能策略填充电/放电功率（注意同时段只保留一个方向）；
3. 用购电/售电把每段配平（同段只保留购或售其一）；
4. 校验 SOC 轨迹：`SOC_t = SOC_{t-1} + 100·(η_c·P_ch − P_dis/η_d)·Δt / C`，保证全段在 `[SOC_min, SOC_max]` 内；
5. 若填了 `soc_pct` 列，确保与第 4 步一致；
6. 若给了末段目标/循环条件，调整末段充放电使 `SOC_N` 达标；
7. 运行脚本，按 `findings` 的 `suggestion` 逐条修正，再跑一次直到 `verdict: pass`。

## 6. 常见输入错误

- **单位混用**：负荷写 MW、储能容量写 MWh 就直接代入 → SOC 或功率明显不合理或全为 0；先在表格里统一换算为 kW / kWh。
- **SOC 写法**：`soc_pct` 写成 0.55（小数形式）会被当成 0.55% → 触发 `SOC-002`；应写 55。
- **时长漏填**：既无 `duration_h` 也无 `start/end`，又不传 `--default-dt-h` → `TIME-001`。
- **漏行缺时段**：`period` 为 1,2,4 → `PERIOD-001`（缺 3）。
- **用负号表示方向**：例如把售电写成 `grid_buy_kw = -100` → `NEG-002`；请改用 `grid_sell_kw = 100`。
- **CSV 表头拼错**：缺少 `load_kw` 列会直接以退出码 2 结束（`输入错误：CSV 缺少必需列 load_kw`）。
