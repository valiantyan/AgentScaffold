# 核心不变量

> 记录绝不可被破坏的运行时、数据、安全与性能约束。凡是能用自动化测试或静态脚本断言的不变量，请同步在 `./scripts/check.sh` 或 E2E 中强制验证。

## 模板条目

- **<不变量名称>**：说明必须始终成立的条件、违反后果以及验证位置（单测 / E2E / 静态门禁）。

## 脚手架自带不变量

- **需求冻结先行**：`01-clarification.md` 未处于 `Confirmed`、`02-requirements.md` 未处于 `Approved` 前，严禁进入业务编码。
- **验收契约零漂移**：`04-acceptance.md` 的验收清单必须与 `02-requirements.md` 完全一致，严禁删减、改写或私自将 `e2e` 降级为 `manual`。
- **报告可重现防伪**：`05-e2e-report.md` 只能由 `scripts/generate-e2e-report.py` 从 `04-acceptance.md` 与 `evidence/` 确定性生成，CI 逐字节核对一致性。
