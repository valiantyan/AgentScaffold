# 本地 E2E 测试与证据契约

本模板采用 **「本地执行 E2E + CI 校验报告与证据一致性」** 模式：CI 不在云端启动设备/浏览器/环境重跑 E2E，而是严格核验提交的 `evidence/` 与 `05-e2e-report.md` 是否真实对应 `04-acceptance.md`。

## 1. 统一执行入口

```bash
./scripts/e2e.sh docs/tasks/<id>-<slug>
```

工作流程：
1. 若仓库根目录存在可执行的 `scripts/e2e-project.sh`，`./scripts/e2e.sh` 会自动调用 `./scripts/e2e-project.sh <task-dir>` 执行真实 E2E 测试。
2. 随后自动调用 `python3 scripts/generate-e2e-report.py <task-dir>`，依据 `04-acceptance.md` 与 `evidence/` 确定性生成 `05-e2e-report.md`。

## 2. 证据文件契约

### `evidence/e2e-results.json`（必需，覆盖全部 `verify: e2e` 的 `AC-xx`）

```json
{
  "runner": "playwright | e2e | cargo | pytest | shell",
  "command": "./scripts/e2e-project.sh docs/tasks/0001-user-login",
  "executed_at": "2026-12-29T12:00:00Z",
  "results": [
    {
      "ac_id": "AC-01",
      "status": "PASS",
      "log": "evidence/AC-01.log",
      "summary": "登录成功并跳转首页"
    }
  ]
}
```

约束：
- `executed_at` 为必填非空时间戳（报告生成完全依赖该字段，**严禁**使用当前系统时间，确保报告可逐字节重现）。
- `results` 中每条 `ac_id` 必须唯一且存在于 `04-acceptance.md` 中，禁止遗漏或塞入未登记的 ID。
- `status` 仅接受 `"PASS"` 或 `"FAIL"`；任一非 `PASS` 均会导致校验失败。
- `log` 必须是位于 `<task-dir>/evidence/` 目录内的安全相对路径（禁止绝对路径、`..` 越界，以及指向 `e2e-results.json` 或 `manual-signoff.json` 自身），文件必须真实存在且**非空**。

### `evidence/manual-signoff.json`（仅当存在经批准的 `verify: manual` 条目时必需）

```json
{
  "results": [
    {
      "ac_id": "AC-02",
      "status": "PASS",
      "verified_by": "@reviewer",
      "verified_at": "2026-12-29",
      "evidence": "evidence/AC-02-manual.md",
      "summary": "已在大屏真机核验视觉间距"
    }
  ]
}
```

约束：
- 默认所有 `AC-xx` 必须为 `e2e`；**仅在 `02-requirements.md` 与 `04-acceptance.md` 冻结阶段经人工显式批准**、且填写非占位 `人工豁免理由` 时，才允许标记为 `manual`。
- **严禁 Agent 自行将 `e2e` 降级为 `manual`**；`verify-tasks.py` 会直接拦截 `02` 与 `04` 的任何不一致。
- `evidence` 必须为 `<task-dir>/evidence/` 内真实存在的非空相对路径文件（同样禁止指向 `e2e-results.json` 或 `manual-signoff.json` 自身）。

## 3. 防伪校验机制

`scripts/verify-tasks.py` 会执行以下硬校验：
1. 重跑渲染逻辑并与仓库中的 `05-e2e-report.md` 做**逐字节比对**（手改报告文字、状态或哈希均会立即失败）。
2. 重新计算每个证据文件的 **SHA-256** 摘要并与报告比对（替换/清空日志也会失败）。
3. 校验每条 `AC-xx` 均有合法证据且状态为 `PASS`。

## 4. `scripts/e2e-project.sh` 接入示例

按项目技术栈实现 `scripts/e2e-project.sh`（赋予 `chmod +x`），核心逻辑仅需 3 步：
1. 针对目标 `<task-dir>` 运行真实 E2E 用例（如 `npx playwright test`、`npx e2e run`、`cargo test --test e2e`、`pytest tests/e2e` 或 `curl` 冒烟脚本），并将各 `AC-xx` 输出重定向到 `<task-dir>/evidence/<AC-ID>.log`。
2. 汇总各 `AC-xx` 的真实退出码（0 → `PASS`，非 0 → `FAIL`）写入 `<task-dir>/evidence/e2e-results.json`。
3. 以真实测试结果退出（不必自己渲染 Markdown，交由 `./scripts/e2e.sh` 调用 `generate-e2e-report.py` 统一生成）。
