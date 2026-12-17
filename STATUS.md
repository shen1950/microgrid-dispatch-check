# STATUS — microgrid-dispatch-check

## 目标

开发并发布「微电网/储能调度方案核查」Skill（规范名 `microgrid-dispatch-check`）：对给定的微电网/储能调度计划（CSV/JSON）做离线约束核查——功率平衡、SOC 上下限与能量递推、充放电功率上限与同时充放、电网购售电上限与同时购售、弃电/切负荷非负与记录、放电/充电/SOC 备用容量、时间步长与缺时段、末段/循环 SOC 条件——纯 Python 3 标准库，输出中文 Markdown/JSON 报告与退出码；同时作为公开 GitHub 作品、本机玻尔技能与玻尔云端公开 Skill 交付。

## 当前状态

**已完成：本地测试全绿 + 双轮 lint 体检 + 本机安装读回 sha256 一致 + 已推送 GitHub 公开仓库 + 玻尔云端已发布 1.0.0 且可见性 public**。

- 工作副本：`projects/01-agent-tooling/microgrid-dispatch-check`
- 公开仓库：<https://github.com/shen1950/microgrid-dispatch-check>（public，默认分支 `main`，API 创建 HTTP 201）
- 远端：`origin = git@github.com:shen1950/microgrid-dispatch-check.git`
- 初始提交：`5af8c2d`（`feat: add microgrid-dispatch-check skill for dispatch plan constraint checking`）；STATUS、回执与仓库内 `.wsbaseline.json` 在后续提交入库
- 本机安装：`~/.bohrium/skills/microgrid-dispatch-check/`（9 个文件：SKILL.md、README.md、LICENSE、scripts/dispatch_check.py、scripts/README.md、references/*.md ×3、tests/test_dispatch_check.py；读回 sha256 与工作副本/暂存包全部一致；`.bohrium` 经 `os.lstat` 检测为真实目录非 Junction，仅新建本 Skill 子目录，未改动其他 Skill）
- 玻尔云端：skill id **2588**，名称 `microgrid-dispatch-check`，版本 `1.0.0`，versionId `skillver_Vbbrbhsx78XgAb0hn5oj6t1I`，draft revision 1，发布时间 `2026-12-17T19:01:58.421Z`；publish-check `publishable=true`、5 项检查全 passed、checksum `63661b917914ddccd279ade6af3426ab5092a26695aa53adbf35b555609eb79b`；先 `visibility private` 后 `visibility public` 成功（回执见 `output/cloud_publish_receipt.json` / `.md`）；`scixVisible=false`（科学空间展示开关，待用户确认是否需网页端开启）

## 完成内容

- `SKILL.md`：frontmatter 仅 `name: microgrid-dispatch-check` 与单行 `description`（触发场景 + 非触发边界：不替代 EMS 实时控制/安全稳定校核/保护整定，不做优化求解与电池老化仿真）；正文含何时用/何时不用、工作流、参数表、规则速查、口径摘要、输入速览、限制免责、资源与自检命令。
- `scripts/dispatch_check.py`：统一 CLI（纯标准库：argparse/csv/io/json/math/re/datetime/pathlib/typing），实现：
  - 输入：CSV 或 JSON（`{"periods":[...]}` 或数组；字段大小写不敏感）；时长来源 `duration_h` > `duration_min` > `start/end` 推算（支持 `24:00`）> `--default-dt-h`；`--format` 可强制格式；
  - 参数：`--capacity-kwh`、`--soc-min/--soc-max/--soc-init`、`--max-charge-kw/--max-discharge-kw`、`--eta-charge/--eta-discharge`、`--eff-mode both|charge|discharge|none`、`--soc-tol-pct`、`--soc-end/--soc-end-tol`、`--cyclic/--cyclic-tol`、`--allow-simultaneous-charge-discharge`、`--grid-import-limit-kw/--grid-export-limit-kw`、`--balance-tol-kw/--balance-tol-rel`、`--reserve-discharge-kw/--reserve-charge-kw/--reserve-soc-kwh/--reserve-horizon-h/--reserve-basis end|start/--reserve-profile`、`--default-dt-h`、`--json/--out-json/--out-md/--quiet/--fail-on error|warn|info|never`、`--version`；
  - 规则 25 个（`DATA-001`、`TIME-001/002/003`、`PERIOD-001/002/003`、`NEG-001/002`、`CURT-001/002`、`SHED-001/002`、`BAL-001`、`BATT-001/002/003`、`SOC-001~006`、`GRID-001/002/003`、`RES-001/002/003`），每条 finding 带规则 id、严重度、时段、行号、字段、实际值、限值、单位、中文说明、修复建议；
  - 输出：默认 Markdown 报告（关键统计、违规明细、逐时段结果、弃电/切负荷记录、未评估项、参数回显、口径假设），`--json` 输出结构化 JSON（`tool/version/generated_at/input/parameters/summary/findings/events/periods/not_evaluated/assumptions/disclaimer/fail_on/failed/verdict`）；
  - 退出码：0 通过；1 达到 `--fail-on` 阈值；2 输入/参数/输出错误（stderr 中文 `输入错误：`/`参数错误：`）；缺容量/初值/上限/备用要求时写入 `not_evaluated`，不伪造通过。
- `references/formulas.md`：符号与单位（kW/kWh/h、SOC 0–100 百分数）、功率平衡公式、SOC 递推与四种效率模式、SOC 回显与上下限、末段/循环条件、备用能力公式与可配口径、时间/时段编号、汇总口径、4 时段算例。
- `references/rules.md`：完整规则表（含触发条件、字段、说明）、未评估项清单、11 条误报风险与复核建议、严重度与退出码矩阵。
- `references/dispatch-plan-template.md`：CSV/JSON 字段字典与合法示例、最小 JSON 示例、备用 profile（JSON/CSV）模板、24 h 典型调度模板、填表与核查顺序、常见输入错误。
- `scripts/README.md`、`README.md`（中文）、`LICENSE`（MIT）、`.gitignore`、`.wsproject`（`keep_in_root: ["SKILL.md"]`）。
- `tests/test_dispatch_check.py`：**73 个标准库 unittest 用例**（见下）。
- `output/`：`example_valid.json` + 报告（零违规）、`example_violations.json` + 报告（11 条违规/8 类规则）、`cloud_publish_receipt.json/.md`、`github_repo_receipt.json`、`lint-summary.md`。
- `_scratch/2026-12-18/`：一次性脚本 `create_github_repo.py`、云端暂存目录与 ZIP、lint 报告存档（`lint-reports/`）、玻尔接口原始回执（`bohrium/`）。

## 验证结果

1. **单元测试（工作副本）**：`py -3 -m unittest discover -s tests` → **Ran 73 tests, OK**（约 0.23 s）。覆盖：
   - 解析辅助：`parse_clock`（含 `24:00`、越界/格式错）、`to_float`（科学计数、nan/inf/布尔/空值）；
   - 合法调度：4 时段含光伏/风电/购电/充放电/声明 SOC/备用/末段目标 → 零违规、退出码 0、summary 总量与逐时段 SOC 值（59.5 / 48.9737 / 38.4474 / 57.4474）；CSV 与 JSON 结果一致、CSV 行号 2..5；顶层数组与自动编号；柴油/其他电源；弃电 200 kW·h 与切负荷 200 kW·h 各自零违规并被 `events` 与汇总记录；多余字段/meta 忽略；
   - 平衡与负值：缺口/盈余 `BAL-001`（符号实际值、容差限值）、绝对/相对容差边界、负负荷 `NEG-001`、负 pv `NEG-002`、负弃电 `CURT-001`、负切负荷 `SHED-001`、弃电超可再生 `CURT-002`（warn）、切负荷超负荷 `SHED-002`（warn）；
   - 储能/SOC：充电超限 `BATT-001`、放电超限 `BATT-002`、同时充放 `BATT-003` 与 `--allow-simultaneous-charge-discharge` 放行；SOC 超上/下限 `SOC-001/002`；SOC 恰好等于上限 90.0% 且充电=5/5 kW、购电=10/10 kW 极限边界零违规；SOC 恰好等于下限 10.0% 且放电=5/5 kW 零违规；声明 SOC 偏 1.0 触发 `SOC-004`；回显容差 0.5 边界（60.5 通过、60.51 触发）；初始 SOC 越界 `SOC-003`（period 0、row null）；末段目标 `SOC-005` 与容差内通过；循环 `--cyclic` 通过（回到 50%）与失败 `SOC-006`（55% vs 50%）；四种 `--eff-mode` 充/放递推值（both/charge/discharge/none → 59/59/60/60 与 37.5/40/37.5/40）；无初值仅按声明 SOC 查上下限并列出未评估；末段条件无递推时入 not_evaluated；时长 0 中断后续 SOC 链；
   - 电网：购电超限 `GRID-001`、售电超限 `GRID-002`、同时购售 `GRID-003`、恰好等于上限零违规、未给上限时入 not_evaluated；
   - 备用：放电/充电/SOC 三项不足 `RES-001/002/003`（actual/limit 与单位）；恰好等于能力边界零违规；horizon=2 h 能力折半（50 通过、51 触发）；`end` vs `start` 口径差异（期末通过、期初报 RES-001+RES-003）；`--reserve-profile` JSON 按时段覆盖（仅 period 2 触发）与 CSV 读取；profile 缺失退出码 2；无容量/无要求时入 not_evaluated；
   - 时间与时段：时长为 0/负 `TIME-001`、>24 h `TIME-002` warn 与 `--fail-on warn`、缺时长 + `--default-dt-h 0.5`（总负荷 50 kWh）、`start/end` 推算 1.5 h 与 `23:00–24:00` 1.0 h、`duration_min 30`→0.5 h、非法/倒序起止时刻 `TIME-001`、`duration_h` 与起止不一致 `TIME-003` warn（能量按 duration_h=2 h）、相邻不连续 `TIME-003` 与 `24:00→00:00` 连续不报；缺时段 `PERIOD-001`、重复/非法/非正 `PERIOD-002`、乱序 `PERIOD-003`；CSV 行内 load 缺值/非数值 `DATA-001`（行号 3、4）、缺 `load_kw` 列退出码 2；
   - CLI/输出：JSON 顶层与 finding 字段完整、报告不含临时绝对路径；`--out-json/--out-md --quiet` 落盘且 stdout 为空、Markdown 含各章节与规则 id；默认 Markdown stdout；`--fail-on` 四档阈值与 verdict/failed；`--quiet` 保留退出码 1；`--help`/`--version`；`--input` 选项、`--format` 覆盖；缺文件/坏 JSON/错结构/空 CSV/空数组退出码 2 且 stderr `输入错误`；12 组非法参数 + 无输入退出码 2 且 stderr `参数错误`。
2. **Skill 体检（scix-skill-lint）**：
   - 项目目录：error **0** / warn **2** / info **1**（PASS，`--run-tests` 通过）；2 个 warn 均为 `CLOUD003`（`output/`、`_scratch/` 属本地产出/草稿目录，按规范不上云）；info 为 `TEST001`；脚本编译 ok、`--help` ok。报告存档 `_scratch/2026-12-18/lint-reports/project/`。
   - 干净上云暂存包（`_scratch/2026-12-18/cloud-stage/microgrid-dispatch-check/`，9 个文件）：error **0** / warn **0** / info **1**（PASS，`--run-tests` 通过），报告存档 `_scratch/2026-12-18/lint-reports/cloud-stage/`；ZIP `microgrid-dispatch-check.zip` 53,443 字节，sha256 `9d3089d8f1990445d829ff0771319135392b85f646ab84b266640448f0056629`（≤ 20 MiB）。
3. **本机安装与读回校验**：9 个文件 sha256 全部一致（SKILL.md `9d2e25bc…`、scripts/dispatch_check.py `baf495f1…`、references/formulas.md `64f4ca8d…`、references/rules.md `02279867…`、references/dispatch-plan-template.md `34fa0a91…`、README.md `d8c6c4f3…`、LICENSE `fc5495c5…`、scripts/README.md `8a74d7f3…`、tests/test_dispatch_check.py `0f1d6998…`）；安装目录跑 `dispatch_check.py --version` 输出 `microgrid-dispatch-check 1.0.0`。
4. **GitHub**：API 预查 404 → `POST /user/repos` 返回 **201**（private=false，default_branch=main）；`git push -u origin main` 成功；`git ls-remote origin` HEAD 与 refs/heads/main 均为 `5af8c2d147895c19443434b14ec481d6d30eebb4`（SSH 身份 shen1950）。
5. **玻尔云端发布（ZIP 链路）**：查重（`skills list` 774 项无同名/近似；`skills search` 3 组关键词 0 命中）→ `preflight`（stagingId `2a20e87b-130b-42c3-a67b-96d865d90a12`，conflict null，version 1.0.0）→ `commit --action create --yes`（id **2588**，draftRevision 1，status drafted）→ `draft get 2588`（revision 1，8 个文件，manifest name/version 正确）→ `draft publish-check 2588 --expected-revision 1`（publishable=true，5 项全 passed，issues []，checksum `63661b91…`）→ `draft publish 2588 --expected-revision 1`（versionId `skillver_Vbbrbhsx78XgAb0hn5oj6t1I`，label 1.0.0）→ `visibility private` 成功 → `visibility public` 成功 → `detail`/`versions list`/`skills list` 复核（stableSkillId 2588、currentPublishedVersionId 一致、列表 774→775、`scixVisible=false`）。
6. **工作区卫生门禁**：`wsweep sweep --project ... --apply` 后 `check` 退出码 0（`.wsbaseline.json` 入库）。

## 已知坑

- **`SKILL.md` 必须在项目根**（玻尔按技能根目录读取），wsweep 默认会把根目录非白名单文档收进 `output/`；已在 `.wsproject` 登记 `keep_in_root: ["SKILL.md"]`，不要删登记或搬走 SKILL.md。
- **体检 CLOUD003 是目录级提示**：项目目录含 `output/`、`_scratch/` 会被提示不应上云；上云包必须在 `_scratch/.../cloud-stage/` 重新暂存并剔除 `.git`、`output`、`_scratch`、`__pycache__`，再对暂存目录 lint。
- **`~/.bohrium` 是真实目录不是 Junction**：只允许新增/更新 `skills/microgrid-dispatch-check/`，不要删、重建或当缓存清理，不要动其他 Skill。
- **安装副本是快照**：工作副本才是源；后续修改后需重新暂存 → lint → 复制并读回 sha256 → 重新发布。
- **SOC 口径**：输入 `soc_pct`/`soc` 按时段**末**值解释、范围 0–100；传递 0–1 小数会被当成 0.55% 触发 `SOC-002`。递推必须同时给 `--capacity-kwh` 与 `--soc-init`；缺任一则不递推并在 `not_evaluated` 注明。
- **效率口径**：默认 `eff_mode=both`，`P_ch/P_dis` 为母线侧功率（充电乘 η_c、放电除 η_d）；若原计划功率是电池直流侧或只在单侧计效率，用 `--eff-mode charge|discharge|none` 或把另一侧 `--eta-*` 设为 1，否则会系统性触发 `SOC-004` 或 `SOC-001/002`。
- **备用全局生效**：`--reserve-*-kw/kwh` 对每个时段都生效；分时段要求用 `--reserve-profile`；能力取期末（默认）还是期初 SOC 用 `--reserve-basis`；备用“持续 H 小时”用 `--reserve-horizon-h`；单位 kW/kWh，MW 需 ×1000。
- **`GRID-003` 无开关**：同段同时购售电一律报 error；`BATT-003` 可用 `--allow-simultaneous-charge-discharge` 放行。
- **`--fail-on never` 仅改变退出码**，不会改变报告的 `summary.violation_count` 与 `findings`；不要用它冒充通过。
- **相对容差/绝对容差**：`BAL-001` 实际容差 = `max(--balance-tol-kw, --balance-tol-rel × max(供给, 需求))`，报告中 `limit` 反映实际采用的容差；边界比较使用 `1e-9` 相对 + `1e-6` 绝对容差，恰好贴线不报。
- **Git 提交身份**：本机全局 `user.name` 为空，提交用 `git -c user.name="shen1950" -c user.email="$(git config user.email)" commit ...`，未修改 git 配置；未打印/未落盘任何 token。
- **本地绝对路径不入库**：项目文档/脚本/测试/报告均使用相对路径与占位符；报告 `input.file` 仅记文件名。

## 下一步 / 待用户事项

1. **重启玻尔客户端或开启下一轮会话**，确认本机安装的 `microgrid-dispatch-check` 被自动发现并可触发（本轮仅完成安装与读回校验 + 版本命令，未验证客户端重新扫描）。
2. **云端 `scixVisible=false`**：`visibility=public` 已生效，但科学空间 Skills 展示开关为 false；如希望在科学空间页面公开展示，请在玻尔网页端个人中心确认/开启（本轮未开浏览器，未做网页端操作）。
3. **可选增强**：多节点/多储能单元、储能可用容量衰减（DoD 随循环变化）、分段效率曲线、逐时段不同电价下的经济性评价等可作为后续版本；修改后需同步：测试 → 双轮 lint → GitHub push → 重新安装并读回 sha256 → 玻尔新版本发布。
