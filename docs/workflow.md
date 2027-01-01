# 协作、任务流与发版规范

## 1. 分支与 Issue 规范

- 建议**先建 GitHub Issue** 明确问题或目标，再从最新 `main` 拉特性分支（如 `feat/<slug>`、`fix/<slug>`、`chore/<slug>`）。
- PR 正文使用 `Closes #<id>` 关联 Issue（推荐规范，不做 CI 硬阻断）。
- **PR 标题必须遵循 Conventional Commits**（CI `verify-tasks.py --check-title` 强阻断，支持逗号分隔多模块 scope 如 `fix(adb,app): ...`）：
  - `feat: ...` / `feat(scope): ...` → Release Please 升次版本号（minor）
  - `fix: ...` / `fix(scope): ...` → Release Please 升修订号（patch）
  - `perf: ...` → 性能优化（默认列入 Changelog）
  - `feat!: ...` 或包含 `BREAKING CHANGE:` → 升主版本号（major）
  - `docs:` / `chore:` / `refactor:` / `test:` / `ci:` → 按配置决定是否触发发版
- 推荐使用 **Squash and merge** 合入 `main`，确保提交历史与 PR 标题一致。

## 2. 改动分级与豁免规则

| 改动类型 | 是否需要任务目录（`docs/tasks/<id>-<slug>/`） | CI 门禁行为 |
| --- | --- | --- |
| 功能需求（`feat`）、架构变更、非平凡缺陷修复 | **必须** | 强校验 01~05 + `evidence/` 全通过 |
| 纯文档/治理/发版元数据改动（`README.md`、`AGENTS.md`、`GLOSSARY.md`、`LICENSE`、`SECURITY.md`、`docs/adr/`、`version.txt`、`CHANGELOG.md`，或仓库可选 `.agentscaffold-exempt` 声明的纯文档路径） | 免建 | 路径命中豁免白名单，自动放行 |
| 单行笔误或极小 `chore` 修复（涉及代码或脚本但无需走完整 4 文档） | 免建（须在 PR 正文写明豁免理由） | 维护者添加 `skip-task-docs` 标签放行（若 PR 同时触碰了 `docs/tasks/*`，被触碰任务仍须通过完整性校验） |
| Release Please 自动生成的发版 PR | 免建 | 自动带 `autorelease: pending` 标签放行 |

> 注意：修改 `scripts/`、`.github/workflows/`、`docs/tasks/` 或任意业务源码目录均**不在**默认路径豁免范围内，且 `.agentscaffold-exempt` 禁止豁免上述受保护门禁目录。修改非豁免业务文件时，PR 必须新建任务目录或实质刷新对应任务的 `05-e2e-report.md` 与 `evidence/` 结果清单（仅微调历史归档任务的 `01`～`03` 文档会被门禁阻断；已归档任务的 `01`～`05` 必需文档禁止在 PR 中删除）。

## 3. 四阶段任务文档流

1. 运行 `./scripts/new-task.sh auto <slug>`（或显式指定编号 `./scripts/new-task.sh 0001 <slug>`，门禁自动拦截重复任务编号）创建 `docs/tasks/<id>-<slug>/`。
2. 完成 `01-clarification.md`，与人工对齐边界与 Non-Goals；人工确认后改为 `Status: Confirmed` 并填写 `Confirmed-By`、`Confirmed-At`。
3. 完成 `02-requirements.md`，列出稳定 `REQ-xx` 与对应 `AC-xx`；人工冻结后改为 `Status: Approved` 并填写 `Approved-By`、`Approved-At`。
4. 完成 `03-execution-plan.md`，确保每个 `REQ-xx` 至少被一个 `TASK-xx` 覆盖。
5. 按计划实施编码，并同步保持 `04-acceptance.md` 为 `Status: Frozen` 且验收表与 `02-requirements.md` 完全一致。
6. 在本地执行 `./scripts/e2e.sh docs/tasks/<id>-<slug>`，自动产出 `05-e2e-report.md` 与 `evidence/`。
7. 执行 `./scripts/check.sh` 全绿后提 PR，等待 CI 通过后合入 `main`。任务目录随 `main` 长期归档保留。

## 4. 自动化版本更新与发版（Release Please）

- 每次合入 `main` 后，`.github/workflows/release-please.yml` 自动运行 `googleapis/release-please-action@v5`。
- 若存在发版类提交（如 `feat`/`fix`/`BREAKING CHANGE`），自动创建/更新 Release PR，维护版本号并在首次发版时自动生成/更新 `CHANGELOG.md`；**合并该 Release PR 后**自动创建 Git Tag 与 GitHub Release。若无发版类提交则静默无动作。
- **一次性仓库设置**：新项目建仓后需在 `Settings → Actions → General → Workflow permissions` 开启 **Read and write permissions** 与 **Allow GitHub Actions to create and approve pull requests**。
- **开启分支保护（Branch Protection）时的注意**：默认使用 `GITHUB_TOKEN` 创建的 Release PR 受 GitHub 防递归限制，不会自动触发 `CI` 工作流（会出现 `action_required` / 无检查结果）。若 `main` 开启了强制状态检查才能合并，可任选其一：① 为 `release-please.yml` 配置带 `contents: write` + `pull-requests: write` 权限的 Fine-grained PAT 或 GitHub App Token（传入 `token:`）；② 合并前由维护者关闭并重开该 Release PR（或在 Actions 页面手动批准运行）以触发 CI。
- **切换语言栈**：默认配置为语言无关 `simple` 模式（维护 `version.txt`）。如需同步语言清单，修改 `release-please-config.json` 中的 `release-type`（如 `rust`、`node`、`python`、`go`）并移除无用的 `version.txt`。
- **禁用自动发版**：直接删除 `.github/workflows/release-please.yml`、`release-please-config.json`、`.release-please-manifest.json` 与 `version.txt` 即可。
