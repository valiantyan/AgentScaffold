# AgentScaffold 领域词汇表

> 本文件替代旧版 `CONTEXT.md` 命名，专用于统一领域语言，**严禁写入实现细节或需求草稿**。初始化新产品后，请用实际业务术语替换或扩展下方示例词条。
> 若仓库演进为多限界上下文（bounded context），可在根目录新增 `GLOSSARY-MAP.md` 指向各子上下文的 `GLOSSARY.md`。

## Language

**任务目录**（Task Directory）:
存放单个非平凡改动完整四阶段文档（`01`~`04`）、自动生成的 `05-e2e-report.md` 与 `evidence/` 证据文件的归档目录，合入 `main` 后长期保留。
_Avoid_: 临时草稿, 工单附件

**需求冻结**（Requirement Freeze）:
经人工显式确认 `01-clarification.md`（`Status: Confirmed`）与 `02-requirements.md`（`Status: Approved`）并锁定 `REQ-xx` / `AC-xx` 编号集合的状态门槛，冻结前禁止进入业务编码。
_Avoid_: 初步对齐, 默许开工

**验收契约**（Acceptance Contract）:
由 `02-requirements.md` 的验收标准表与 `04-acceptance.md` 的验收清单共同构成的一一对应约束，确保实现与收尾阶段不得删减、改写或私自降级验证方式。
_Avoid_: 测试用例备注, 自测清单

**E2E 证据链**（E2E Evidence Chain）:
由本地 E2E 执行产出的结构化结果 JSON、非空原始日志（或经人工批准的人工验收签收文件）以及确定性生成的 `05-e2e-report.md` 与 SHA-256 摘要组成的闭环证明。
_Avoid_: 口头通过, 截图汇总

## Relationships

- 每个 **任务目录** 必须先完成 **需求冻结**，才允许按执行计划开展编码实现。
- **验收契约** 的每一条 `AC-xx` 都必须被 **E2E 证据链** 完整覆盖且校验为 `PASS`。
