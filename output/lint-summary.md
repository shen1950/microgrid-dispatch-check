# Skill 体检摘要 — microgrid-dispatch-check

工具：`scix-skill-lint`（skill_lint.py，项目 `projects/01-agent-tooling/scix-skill-lint/`）

| 对象 | 判定 | error | warn | info | 说明 |
|---|---|---|---|---|---|
| 工作项目目录 `microgrid-dispatch-check/` | PASS | 0 | 2 | 1 | 2 个 warn 为 `CLOUD003`（`output/`、`_scratch/` 属本地产出/草稿目录，按规范不上云）；1 个 info 为 `TEST001`（发现测试文件，`--run-tests` 通过）；`scripts/dispatch_check.py` 编译 ok、`--help` ok |
| 干净上云暂存包 `_scratch/2026-12-18/cloud-stage/microgrid-dispatch-check/` | PASS | 0 | 0 | 1 | 仅 `TEST001` info；`--run-tests` 通过；9 个文件，ZIP 53,443 字节（≤ 20 MiB） |

原始报告存档：`_scratch/2026-12-18/lint-reports/project/` 与 `_scratch/2026-12-18/lint-reports/cloud-stage/`。
