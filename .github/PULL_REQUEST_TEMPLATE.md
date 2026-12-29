## 关联 Issue

- Closes #（建议先建 Issue；若无请说明原因）

## 任务目录 / 豁免说明

- 任务目录：`docs/tasks/<id>-<slug>/`
- 若本次免建任务目录，请勾选并说明原因：
  - [ ] 纯文档 / 治理 / 发版元数据改动（命中路径豁免白名单）
  - [ ] 极小改动，已由维护者添加 `skip-task-docs` 标签，原因：

## 变更摘要

- 简述本次改动的目标与核心实现。

## 验收与 E2E 证据核对

- [ ] `01-clarification.md` 已人工确认（`Status: Confirmed`）
- [ ] `02-requirements.md` 已人工冻结（`Status: Approved`），且 `REQ-xx` 全覆盖
- [ ] `03-execution-plan.md` 已覆盖全部 `REQ-xx`，`04-acceptance.md` 已冻结且与 `02` 一致
- [ ] 已在本地运行 `./scripts/e2e.sh` 生成 `05-e2e-report.md` 与 `evidence/`（未手改报告）
- [ ] 本地运行 `./scripts/check.sh` 已通过

## Merge 风险评估

- **变更性质**：双向门（易回滚） / 单向门（难逆转，需重点审查）
- **爆炸半径**：影响范围说明
- **回滚方式**：`git revert` 或具体回滚步骤
