# scripts/

- `dispatch_check.py`：微电网/储能调度方案约束核查统一 CLI（纯 Python 3 标准库）。

```bash
python3 scripts/dispatch_check.py <plan.csv|plan.json> [参数...]
python3 scripts/dispatch_check.py --help
```

- 输入：逐时段调度计划 CSV 或 JSON；输出：中文 Markdown（默认）或 JSON（`--json`），可 `--out-json` / `--out-md` 落盘。
- 退出码：`0` 通过；`1` 存在达到 `--fail-on` 阈值的违规；`2` 输入或参数错误。
- 公式与口径见 `references/formulas.md`，规则表与误报风险见 `references/rules.md`，输入模板见 `references/dispatch-plan-template.md`。
