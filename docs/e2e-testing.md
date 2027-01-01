# 本地 E2E 测试与证据契约

本模板采用 **「本地执行 E2E + CI 校验报告与证据一致性」** 模式：CI 不在云端启动设备/浏览器/环境重跑 E2E，而是严格核验提交的 `evidence/` 与 `05-e2e-report.md` 是否真实对应 `04-acceptance.md`。

## 1. 统一执行入口

```bash
./scripts/e2e.sh docs/tasks/<id>-<slug>
```

工作流程：
1. `./scripts/e2e.sh` 首先执行 **10ms 前置契约快检**（确认 `01` 已 `Confirmed`、`02` 已 `Approved`、`03` 全覆盖、`04` 已 `Frozen` 且与 `02` 完全一致、无残留模板占位符）；若未通过立即失败退出，避免浪费数分钟实跑 E2E 后因修改 `04` 导致 `Acceptance-SHA256` 失效。
2. 若仓库根目录存在可执行的 `scripts/e2e-project.sh`，自动调用 `./scripts/e2e-project.sh <task-dir>` 执行真实 E2E 测试（执行前会清理旧的 `evidence/e2e-results.json` 以防残留过期通过记录）。
3. 随后自动调用 `python3 scripts/generate-e2e-report.py <task-dir>`，依据 `04-acceptance.md` 与 `evidence/` 确定性生成 `05-e2e-report.md`。

> 混合 `e2e` + `manual` 任务建议：优先完成 `evidence/manual-signoff.json` 签收后再执行 `./scripts/e2e.sh`；若已在当前最终代码上跑通 E2E 且仅后补了人工签收文件，可直接运行 `python3 scripts/generate-e2e-report.py <task-dir>` 重渲染 `05-e2e-report.md`（随后运行 `./scripts/check.sh` 复核），避免重复执行耗时 E2E。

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
4. **0 用例空跑拦截**：对标记为 `PASS` 的 `e2e` 证据日志自动扫描常见运行器空跑特征（Go `no tests to run`、Rust `running 0 tests`、Pytest `collected 0 items`、Python `Ran 0 tests in`、Playwright `No tests found`、Vitest/Jest `Tests 0 passed`、通用 `executed=0` / `0 tests passed` / `0 passing`、JUnit/Maven/Gradle `Tests run: 0`），命中即阻断，防止过滤器拼写错误以退出码 0 骗过门禁。
5. **证据体积预算与敏感信息守卫**：默认限制单证据文件 `<= 2 MiB`、单任务 `evidence/` 总大小 `<= 5 MiB`（可通过环境变量 `AGENTSCAFFOLD_MAX_EVIDENCE_FILE_BYTES` / `AGENTSCAFFOLD_MAX_EVIDENCE_TOTAL_BYTES` 调整），防止大日志或原始截屏导致 Git 仓库永久膨胀；同时自动扫描拦截私钥、GitHub PAT / AWS Key 等高危凭据，并支持通过仓库 `.agentscaffold-deny` 或本地不入仓的 `.git/info/agentscaffold-deny`（格式：`规则标签 :: 正则表达式`，报错仅输出规则标签不回显敏感原文）阻断私有包名或内部域名泄露入仓。

## 4. `scripts/e2e-project.sh` 接入示例

按项目技术栈实现 `scripts/e2e-project.sh`（赋予 `chmod +x`），核心逻辑仅需 3 步：
1. 针对目标 `<task-dir>` 运行真实 E2E 用例（如 `npx playwright test`、`npx e2e run`、`cargo test --test e2e`、`pytest tests/e2e` 或 `curl` 冒烟脚本），并将各 `AC-xx` 输出重定向到 `<task-dir>/evidence/<AC-ID>.log`。
2. 汇总各 `AC-xx` 的真实执行结果写入 `<task-dir>/evidence/e2e-results.json`：**禁止仅凭退出码 0 判 `PASS`**，应同时核验日志中存在明确用例通过标记（防止运行器 0 用例空跑）。
3. 以真实测试结果退出（不必自己渲染 Markdown，交由 `./scripts/e2e.sh` 调用 `generate-e2e-report.py` 统一生成）。

高并发 / 时序敏感类 E2E 的额外自检建议（Shift Left）：
- **多轮防抖动与竞态检测**：并发/网络类 E2E 应在 `e2e-project.sh` 中重复执行多轮（如 Go `-count=5`）并同时对被测进程与测试客户端开启竞态检测（如 `-race`），避免单次侥幸通过掩盖偶发超时、连接重置或夹具竞态。
- **可证伪性自检**：新增关键 E2E 断言后，应至少通过一次破坏核心不变量的反证测试确认用例确实会失败，避免“永远返回绿灯”的空壳测试。
