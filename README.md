# AgentScaffold

语言无关的 AI-Native 工程基础模板（GitHub Template Repository）。零 Harness 绑定、零第三方脚本依赖（兼容 macOS `bash 3.2` 与 Python 3.9+ 标准库），通过四阶段任务文档、编号追踪、确定性 E2E 证据链与自动化门禁，确保任意编码 Agent 从需求澄清到验收交付全程不偏移。

## 核心特性

- **零 Harness 耦合**：以精简的 `AGENTS.md`（+ `CLAUDE.md` 软链）与按需加载的 `docs/` 规范驱动任意 Agent，不绑定特定插件或 Skills。
- **长期领域治理**：预置 `GLOSSARY.md`（领域词汇表）、`docs/adr/`（1–3 句极简 ADR）、`.out-of-scope/`（非目标知识库）与 `CODING_STANDARDS.md`（仅限判断类规范与规则升级阶梯）。
- **四阶段防偏移任务流**：按任务归档 `01-clarification.md` → `02-requirements.md`（人工冻结）→ `03-execution-plan.md` → `04-acceptance.md` → `05-e2e-report.md`，机械化校验 `REQ-xx → TASK-xx → AC-xx` 全覆盖与验收契约一致。
- **防幻觉 E2E 报告**：本地运行 `./scripts/e2e.sh <task-dir>` 产出结构化结果与原始日志，由 `scripts/generate-e2e-report.py` 确定性生成带 SHA-256 摘要的 `05-e2e-report.md`，CI 逐字节核对防止手改或伪造。
- **自动化版本与发版**：集成 `release-please` 与 Conventional Commits PR 标题门禁，合入 `main` 后自动提 Release PR、维护版本号与 `CHANGELOG.md`。

## 四阶段任务流

```text
01-clarification.md  ──(人工确认 Confirmed)──►  02-requirements.md (REQ-xx / AC-xx)
                                                       │
                                                (人工冻结 Approved)
                                                       ▼
                                               03-execution-plan.md (TASK-xx → REQ-xx)
                                                       │
                                                 (编码与单元验证)
                                                       ▼
                                               04-acceptance.md (Frozen，与 02 严格一致)
                                                       │
                                            (./scripts/e2e.sh 本地实跑)
                                                       ▼
                                               evidence/ + 05-e2e-report.md (自动生成，SHA-256)
                                                       │
                                                (./scripts/check.sh & CI 门禁)
                                                       ▼
                                                PR 合并 → Release Please 自动升版发版
```

## 新项目 5 分钟初始化

使用 GitHub 的 **Use this template** 创建新仓库后，按顺序完成：

1. **替换项目描述**：更新 `README.md`、`AGENTS.md` 开头定位说明，以及 `GLOSSARY.md`、`docs/architecture.md`、`docs/invariants.md` 中的占位内容。
2. **开启 GitHub Actions 创建 PR 权限**：进入仓库 `Settings → Actions → General → Workflow permissions`，勾选 **Read and write permissions** 与 **Allow GitHub Actions to create and approve pull requests**（`release-please` 必需），或直接执行：
   ```bash
   gh api -X PUT repos/<owner>/<repo>/actions/permissions/workflow -F default_workflow_permissions=write -F can_approve_pull_request_reviews=true
   ```
3. **确认发版策略**：默认使用语言无关的 `simple` 模式维护 `version.txt` + `CHANGELOG.md`。如使用 Rust / Node / Python / Go，请按 [docs/workflow.md](docs/workflow.md) 修改 `release-please-config.json` 的 `release-type`（或删除 `release-please.yml` 禁用自动发版）。
4. **接入项目构建与检查钩子（可选）**：新增可执行的 `scripts/check-project.sh` 接入你的 Formatter / Linter / Build / Unit Test；`./scripts/check.sh` 会自动调用它。
5. **接入本地 E2E 执行器**：新增可执行的 `scripts/e2e-project.sh`，按 [docs/e2e-testing.md](docs/e2e-testing.md) 规范产出 `evidence/e2e-results.json` 与日志文件；`./scripts/e2e.sh` 会自动调用它并生成 `05-e2e-report.md`。

## 目录结构

```text
.
├── AGENTS.md                        # Agent 入口与按需加载路由表
├── CLAUDE.md -> AGENTS.md           # Claude Code 等工具软链兼容
├── GLOSSARY.md                      # 领域词汇表（不含实现细节）
├── CODING_STANDARDS.md              # 判断类编码规范与规则升级阶梯
├── version.txt                      # 默认版本号文件（simple 模式）
├── release-please-config.json       # Release Please 配置（首次发版自动生成 CHANGELOG.md）
├── .release-please-manifest.json    # Release Please 当前版本清单
├── .out-of-scope/                   # 概念级非目标知识库
├── .github/
│   ├── ISSUE_TEMPLATE/              # 功能需求与缺陷报告表单
│   ├── PULL_REQUEST_TEMPLATE.md     # PR 模板
│   └── workflows/
│       ├── ci.yml                   # PR 标题 / 任务文档门禁 / check.sh
│       └── release-please.yml       # 自动升版、CHANGELOG 与 Release
├── docs/
│   ├── adr/                         # 1–3 句极简架构决策记录
│   ├── architecture.md              # 分层与依赖边界模板
│   ├── invariants.md                # 核心不变量模板
│   ├── workflow.md                  # 协作、豁免、PR 与发版规范
│   ├── e2e-testing.md               # 本地 E2E 契约与报告防伪规范
│   └── tasks/
│       ├── .templates/              # 01~04 标准任务文档模板
│       └── <id>-<slug>/             # 归档任务目录（01~05 + evidence/）
└── scripts/
    ├── new-task.sh                  # 一键创建任务目录
    ├── check.sh                     # 全量静态门禁与自测入口
    ├── e2e.sh                       # 本地 E2E 统一入口
    ├── task_contract.py             # 文档解析、契约校验与报告渲染共享模块
    ├── generate-e2e-report.py       # 确定性生成 05-e2e-report.md
    ├── verify-tasks.py              # 单任务 / 全量 / PR Gate 校验器
    └── tests/test_task_gates.py     # 门禁脚本自身单元测试
```

## 常用命令

```bash
# 创建新任务目录（支持显式四位编号或 auto 自动递增防重号）
./scripts/new-task.sh auto user-login

# 执行本地 E2E（先 10ms 前置快检 01~04 契约，再跑测试并生成 05-e2e-report.md）
./scripts/e2e.sh docs/tasks/0001-user-login

# 运行全量质量门禁（语法检查 + 脚本单测 + 任务一致性 + 可选 check-project.sh）
./scripts/check.sh

# 下游接入仓库与上游 AgentScaffold 核对 / 一键同步 12 个核心锁定文件
python3 scripts/verify-tasks.py --check-scaffold ../AgentScaffold
python3 scripts/verify-tasks.py --sync-scaffold ../AgentScaffold
```
