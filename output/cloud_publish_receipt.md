# 云端与 GitHub 发布回执 — microgrid-dispatch-check 1.0.0

- 玻尔云端 Skill：`microgrid-dispatch-check`（skill id **2588**，stableSkillId 2588）
- 版本：`1.0.0`，versionId `skillver_Vbbrbhsx78XgAb0hn5oj6t1I`，draft revision 1，发布时间（UTC）`2026-12-17T19:01:58.421Z`
- 可见性：先 `bohr skills visibility microgrid-dispatch-check --visibility private`（回执 `visibility=private`），随后 `--visibility public` 成功（回执 `visibility=public`）
- publish-check：`publishable=true`，checksum `63661b917914ddccd279ade6af3426ab5092a26695aa53adbf35b555609eb79b`（sha256-v1），8 个文件 / 174179 字节，五项检查（draft_revision / skill_md / manifest / file_integrity / package）全部 passed，issues 为空
- ZIP 暂存：stagingId `2a20e87b-130b-42c3-a67b-96d865d90a12`，preflight 冲突 `null`，version `1.0.0`
- `scixVisible`：`false`（科学空间展示开关；是否需在玻尔网页端开启待用户确认）
- 查重：`bohr skills list` 从 774 → 775 项，新增本条；`skills search` 三组关键词（microgrid-dispatch-check / microgrid dispatch / 微电网 调度）均 0 命中，无同名冲突
- 上传包内容（9 个文件）：SKILL.md、README.md、LICENSE、scripts/dispatch_check.py、scripts/README.md、references/formulas.md、references/rules.md、references/dispatch-plan-template.md、tests/test_dispatch_check.py
- 原始回执：`_scratch/2026-12-18/bohrium/`（preflight / commit / draft_get / publish_check / publish / visibility_private / visibility_public / detail / versions / skills_list*）

## GitHub

- 公开仓库：<https://github.com/shen1950/microgrid-dispatch-check>（public，默认分支 main，API 创建 HTTP 201）
- 远端：`git@github.com:shen1950/microgrid-dispatch-check.git`
- 初始提交：`5af8c2d` `feat: add microgrid-dispatch-check skill for dispatch plan constraint checking`
- 推送：`git push -u origin main` 成功；`git ls-remote origin` 复核 HEAD 与 refs/heads/main 指向 `5af8c2d147895c19443434b14ec481d6d30eebb4`

## 本机安装

- 位置：`~/.bohrium/skills/microgrid-dispatch-check/`（`.bohrium` 经 `os.lstat` 检测为真实目录非 Junction；仅新建本 Skill 子目录，未动其他 Skill）
- 9 个文件读回 sha256 与工作副本/暂存包全部一致（`readback_match=true`）；安装目录执行 `dispatch_check.py --version` 返回 `microgrid-dispatch-check 1.0.0`
- SKILL.md `9d2e25bc47213913f19d609f773264a1638182411356b00bfbc7e033a0290e9a`，dispatch_check.py `baf495f1b3ec0a442b9fb72d9861a5e8dd892997aedbe710b36144f87681c00a`
