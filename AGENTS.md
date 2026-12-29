# Agent 工程指南

> 初始化新项目时，请将本段替换为项目的一句话定位与核心技术栈说明。

本仓库是语言无关的通用工程脚手架，通过**四阶段任务文档 + 编号追踪 + 确定性 E2E 证据链 + 自动化门禁**保证从需求到验收全程不偏移。

## 常用命令

- 新建任务目录：`./scripts/new-task.sh <id> <slug>`（示例：`./scripts/new-task.sh 0001 user-login`）
- 生成 E2E 验收报告：`./scripts/e2e.sh docs/tasks/<id>-<slug>`
- 全量质量门禁：`./scripts/check.sh`

## 全局红线（始终生效）

1. **门禁必过**：提交或发起 PR 前必须通过 `./scripts/check.sh`（退出码为 0）；若项目接入了 `scripts/check-project.sh`，会一并执行。
2. **四阶段任务文档与冻结卡点**：所有功能需求、架构变更与非平凡缺陷必须创建 `docs/tasks/<id>-<slug>/`，按顺序完成 `01-clarification.md`（人工确认 `Status: Confirmed`）→ `02-requirements.md`（人工冻结 `Status: Approved`）→ `03-execution-plan.md` → 编码 → `04-acceptance.md`（`Status: Frozen`）→ 本地执行 `./scripts/e2e.sh` 生成 `05-e2e-report.md`。**严禁未确认需求先编码，严禁手改 `05-e2e-report.md`，严禁未经人工批准擅自将 `e2e` 降级为 `manual`。**
3. **Issue 先行、PR 闭环与 Conventional Commits**：建议先建 Issue 并在 PR 中使用 `Closes #<id>` 关联；PR 标题必须遵循 Conventional Commits（如 `feat: ...`、`fix: ...`、`docs: ...`、`chore: ...`）；合入 `main` 后由 Release Please 自动维护版本号与 `CHANGELOG.md`。纯 `docs/`、`chore/` 或单行笔误修复可豁免任务目录，但须在 PR 说明豁免原因。
4. **领域词汇与非目标边界**：设计功能、命名公开概念或撰写文档时遵循根目录 `GLOSSARY.md`；提出新方案前先检查 `.out-of-scope/` 与 `docs/adr/`，避免重复讨论已否决方向。

## 按需加载专题规范

仅在任务命中对应场景时读取下表文档，未命中的保持未读：

| 触发场景 | 必读文档 |
| --- | --- |
| 定义/修改领域术语、命名公开类型或模块概念 | `GLOSSARY.md` |
| 评估新需求是否属于非目标范围 | `.out-of-scope/` |
| 涉及难逆转的技术选型、架构边界或权衡决策 | `docs/adr/`（变更决策时建新 ADR 并在 `Considered Options` 记旧方案，同时删除旧 ADR） |
| 编写或评审业务代码（工程判断类规范） | `CODING_STANDARDS.md` |
| 新增模块、调整分层或依赖方向 | `docs/architecture.md` |
| 涉及运行时安全、数据一致性、并发或核心约束 | `docs/invariants.md` |
| 建任务、拉分支、提 PR、豁免规则或发版流程 | `docs/workflow.md` |
| 接入或运行本地 E2E、伪造防护与报告生成 | `docs/e2e-testing.md` |
