#!/usr/bin/env bash
set -euo pipefail

if [ "$#" -ne 2 ]; then
  echo "用法: ./scripts/new-task.sh <id|auto> <slug>" >&2
  echo "示例: ./scripts/new-task.sh 0001 user-login" >&2
  echo "      ./scripts/new-task.sh auto user-login" >&2
  exit 1
fi

TASK_NUM="$1"
TASK_SLUG="$2"

if [[ "$TASK_SLUG" == *$'\n'* ]] || [[ ! "$TASK_SLUG" =~ ^[a-z0-9][a-z0-9-]*$ ]]; then
  echo "错误: <slug> 必须仅包含小写字母、数字与连字符（且不以连字符开头），收到: $TASK_SLUG" >&2
  exit 1
fi

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TASKS_ROOT="$REPO_ROOT/docs/tasks"
TEMPLATE_DIR="$TASKS_ROOT/.templates"

if [ ! -d "$TEMPLATE_DIR" ]; then
  echo "错误: 找不到模板目录 $TEMPLATE_DIR" >&2
  exit 1
fi

if [ "$TASK_NUM" = "auto" ]; then
  MAX_NUM=0
  if [ -d "$TASKS_ROOT" ]; then
    for entry in "$TASKS_ROOT"/*; do
      [ -e "$entry" ] || [ -L "$entry" ] || continue
      base="$(basename "$entry")"
      if [[ "$base" =~ ^([0-9]{1,6})-[a-z0-9][a-z0-9-]*$ ]]; then
        num=$((10#${BASH_REMATCH[1]}))
        if [ "$num" -gt "$MAX_NUM" ]; then
          MAX_NUM="$num"
        fi
      fi
    done
  fi
  TASK_NUM="$(printf '%04d' "$((MAX_NUM + 1))")"
else
  if [[ "$TASK_NUM" == *$'\n'* ]] || [[ ! "$TASK_NUM" =~ ^[0-9]{1,6}$ ]]; then
    echo "错误: <id> 必须为 1-6 位数字或 auto，收到: $TASK_NUM" >&2
    exit 1
  fi
  REQ_INT=$((10#$TASK_NUM))
  if [ -d "$TASKS_ROOT" ]; then
    for entry in "$TASKS_ROOT"/*; do
      [ -e "$entry" ] || [ -L "$entry" ] || continue
      base="$(basename "$entry")"
      if [[ "$base" =~ ^([0-9]{1,6})-[a-z0-9][a-z0-9-]*$ ]]; then
        existing_int=$((10#${BASH_REMATCH[1]}))
        if [ "$existing_int" -eq "$REQ_INT" ]; then
          echo "错误: 任务编号 $TASK_NUM 已被现有目录占用: docs/tasks/$base" >&2
          exit 1
        fi
      fi
    done
  fi
fi

TASK_ID="${TASK_NUM}-${TASK_SLUG}"
TARGET_DIR="$TASKS_ROOT/$TASK_ID"

if [ -e "$TARGET_DIR" ] || [ -L "$TARGET_DIR" ]; then
  echo "错误: 任务目录已存在: $TARGET_DIR" >&2
  exit 1
fi

mkdir -p "$TARGET_DIR/evidence"

for tmpl in 01-clarification.md 02-requirements.md 03-execution-plan.md 04-acceptance.md; do
  if [ ! -f "$TEMPLATE_DIR/$tmpl" ]; then
    echo "错误: 缺少模板文件 $TEMPLATE_DIR/$tmpl" >&2
    exit 1
  fi
  sed "s/{{TASK_ID}}/$TASK_ID/g" "$TEMPLATE_DIR/$tmpl" > "$TARGET_DIR/$tmpl"
done

echo "已创建任务目录: docs/tasks/$TASK_ID"
echo "下一步: 填写 01-clarification.md 并经人工确认（Status: Confirmed），再进入 02-requirements.md 冻结。"
