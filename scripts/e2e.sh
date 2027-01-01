#!/usr/bin/env bash
set -euo pipefail

if [ "$#" -ne 1 ]; then
  echo "用法: ./scripts/e2e.sh <task-dir>" >&2
  echo "示例: ./scripts/e2e.sh docs/tasks/0001-user-login" >&2
  exit 1
fi

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TASK_DIR="$1"

if [ ! -d "$TASK_DIR" ]; then
  echo "错误: 任务目录不存在: $TASK_DIR" >&2
  exit 1
fi

if [ ! -f "$TASK_DIR/04-acceptance.md" ]; then
  echo "错误: 缺少 $TASK_DIR/04-acceptance.md，无法执行验收" >&2
  exit 1
fi

mkdir -p "$TASK_DIR/evidence"

PREFLIGHT_MODE="$(python3 - "$REPO_ROOT/scripts" "$TASK_DIR" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import task_contract

task_dir = Path(sys.argv[2])
errors, items, _ = task_contract.validate_task_docs(task_dir, require_report=False)
if errors:
    print("[FAIL] 验收前置契约检查未通过（请先完成 01~04 确认/冻结并消除不一致后再运行 E2E）:", file=sys.stderr)
    for err in errors:
        print(f"  - {err}", file=sys.stderr)
    sys.exit(2)
print("yes" if any(item.verify == "e2e" for item in items) else "no")
PY
)" || {
  rm -f "$TASK_DIR/evidence/e2e-results.json"
  exit 1
}

RUNNER_RC=0
PROJECT_RUNNER="$REPO_ROOT/scripts/e2e-project.sh"
if [ "$PREFLIGHT_MODE" = "yes" ]; then
  if [ -x "$PROJECT_RUNNER" ]; then
    rm -f "$TASK_DIR/evidence/e2e-results.json"
    "$PROJECT_RUNNER" "$TASK_DIR" || RUNNER_RC=$?
  elif [ -e "$PROJECT_RUNNER" ]; then
    echo "错误: scripts/e2e-project.sh 存在但不可执行，请运行 chmod +x scripts/e2e-project.sh" >&2
    exit 1
  elif [ ! -f "$TASK_DIR/evidence/e2e-results.json" ]; then
    cat >&2 <<EOF
尚未接入项目 E2E 执行器（scripts/e2e-project.sh），且 $TASK_DIR/evidence/ 下无执行结果 JSON。
请按 docs/e2e-testing.md 完成以下任一步骤：
  1. 新增可执行的 scripts/e2e-project.sh，运行真实 E2E 并将结果写入 evidence/e2e-results.json 与日志文件；
  2. 或先由真实测试运行器生成 evidence/e2e-results.json（及各 AC-xx 对应非空日志），再重新执行 ./scripts/e2e.sh "$TASK_DIR"。
EOF
    exit 1
  fi
else
  rm -f "$TASK_DIR/evidence/e2e-results.json"
fi

REPORT_RC=0
python3 "$REPO_ROOT/scripts/generate-e2e-report.py" "$TASK_DIR" || REPORT_RC=$?

if [ "$RUNNER_RC" -ne 0 ] || [ "$REPORT_RC" -ne 0 ]; then
  exit 1
fi
