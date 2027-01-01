#!/usr/bin/env python3
"""校验四阶段任务文档、REQ->TASK->AC 追踪链、05-e2e-report.md 防伪、PR 门禁与脚手架同步。"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Dict, List, Optional, Sequence, Set, Tuple

import task_contract

EXEMPT_EXACT_PATHS = {
    "README.md",
    "AGENTS.md",
    "CLAUDE.md",
    "GLOSSARY.md",
    "GLOSSARY-MAP.md",
    "CODING_STANDARDS.md",
    "CHANGELOG.md",
    "LICENSE",
    "LICENSE-MIT",
    "LICENSE-APACHE",
    "SECURITY.md",
    "CONTRIBUTING.md",
    "CODE_OF_CONDUCT.md",
    "version.txt",
    "release-please-config.json",
    ".release-please-manifest.json",
    ".gitignore",
    ".agentscaffold-exempt",
    ".agentscaffold-deny",
    "docs/architecture.md",
    "docs/invariants.md",
    "docs/workflow.md",
    "docs/e2e-testing.md",
    "docs/tasks/.gitkeep",
    ".github/PULL_REQUEST_TEMPLATE.md",
}

EXEMPT_PREFIXES = (
    ".out-of-scope/",
    "docs/adr/",
    "docs/tasks/.templates/",
    ".github/ISSUE_TEMPLATE/",
)

PROTECTED_GATE_PREFIXES = (
    "scripts/",
    ".github/workflows/",
    "docs/tasks/",
)

EXEMPT_LABELS = {"skip-task-docs", "autorelease: pending"}

REQUIRED_FILES = (
    "01-clarification.md",
    "02-requirements.md",
    "03-execution-plan.md",
    "04-acceptance.md",
    "05-e2e-report.md",
)

LOCKED_SCAFFOLD_FILES = (
    "docs/tasks/.gitkeep",
    "docs/tasks/.templates/01-clarification.md",
    "docs/tasks/.templates/02-requirements.md",
    "docs/tasks/.templates/03-execution-plan.md",
    "docs/tasks/.templates/04-acceptance.md",
    "scripts/check.sh",
    "scripts/e2e.sh",
    "scripts/new-task.sh",
    "scripts/task_contract.py",
    "scripts/generate-e2e-report.py",
    "scripts/verify-tasks.py",
    "scripts/tests/test_task_gates.py",
)

EXECUTABLE_LOCKED_FILES = {
    "scripts/check.sh",
    "scripts/e2e.sh",
    "scripts/new-task.sh",
}


def _normalize_repo_path(rel_path: str) -> str:
    return re.sub(r"^(?:\./)+", "", rel_path.replace("\\", "/")).lstrip("/")


def load_custom_exemptions(repo_root: Path) -> Tuple[Set[str], Tuple[str, ...], List[str]]:
    cfg_path = repo_root / ".agentscaffold-exempt"
    exact: Set[str] = set()
    prefixes: List[str] = []
    errors: List[str] = []
    if not cfg_path.is_file():
        return exact, (), errors

    for lineno, raw_line in enumerate(cfg_path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        is_dir_prefix = stripped.endswith("/")
        norm = _normalize_repo_path(stripped)
        if is_dir_prefix and norm and not norm.endswith("/"):
            norm = f"{norm}/"
        if not norm or norm in {".", "./", "/"}:
            errors.append(f".agentscaffold-exempt 第 {lineno} 行路径无效: {stripped!r}")
            continue
        if ".." in norm.split("/") or any(ch in norm for ch in ("*", "?", "[")):
            errors.append(f".agentscaffold-exempt 第 {lineno} 行禁止使用 '..' 或通配符: {stripped!r}")
            continue
        overlaps_protected = any(norm.startswith(prot) for prot in PROTECTED_GATE_PREFIXES) or (
            is_dir_prefix and any(prot.startswith(norm) for prot in PROTECTED_GATE_PREFIXES)
        )
        if overlaps_protected:
            errors.append(f".agentscaffold-exempt 第 {lineno} 行禁止豁免受保护门禁目录或其父目录: {stripped!r}")
            continue
        if is_dir_prefix:
            prefixes.append(norm)
        else:
            exact.add(norm)
    return exact, tuple(prefixes), errors


def is_exempt_path(
    rel_path: str,
    extra_exact: Set[str] = frozenset(),  # type: ignore[assignment]
    extra_prefixes: Sequence[str] = (),
) -> bool:
    norm = _normalize_repo_path(rel_path)
    if norm in EXEMPT_EXACT_PATHS or norm in extra_exact:
        return True
    return any(norm.startswith(prefix) for prefix in (*EXEMPT_PREFIXES, *extra_prefixes))


def extract_task_subpath(rel_path: str) -> Optional[Tuple[str, str]]:
    norm = _normalize_repo_path(rel_path)
    parts = norm.split("/")
    if len(parts) >= 3 and parts[0] == "docs" and parts[1] == "tasks":
        candidate = parts[2]
        if task_contract.TASK_DIR_RE.match(candidate):
            inner = "/".join(parts[3:])
            return candidate, inner
    return None


def extract_task_dir_name(rel_path: str) -> Optional[str]:
    parsed = extract_task_subpath(rel_path)
    return parsed[0] if parsed is not None else None


def find_duplicate_task_numbers(tasks_root: Path) -> List[str]:
    if not tasks_root.is_dir():
        return []
    by_num: Dict[int, List[str]] = {}
    for entry in sorted(tasks_root.iterdir()):
        if entry.name.startswith(".") or not (entry.is_dir() or entry.is_symlink()):
            continue
        num = task_contract.extract_task_number(entry.name)
        if num is not None:
            by_num.setdefault(num, []).append(entry.name)
    return [
        f"docs/tasks/ 存在重复的任务编号 {num:04d}: {', '.join(names)}"
        for num, names in sorted(by_num.items())
        if len(names) > 1
    ]


def _verify_task_list(task_dirs: List[Path], repo_root: Path) -> int:
    failed = False
    for task_dir in task_dirs:
        label = task_dir.relative_to(repo_root)
        errs = verify_task(task_dir, repo_root=repo_root)
        if errs:
            failed = True
            print(f"[FAIL] {label}", file=sys.stderr)
            for err in errs:
                print(f"  - {err}", file=sys.stderr)
        else:
            print(f"[PASS] {label}")
    return 1 if failed else 0


def verify_task(task_dir: Path, repo_root: Optional[Path] = None) -> List[str]:
    errors, _, has_acc_errors = task_contract.validate_task_docs(
        task_dir, require_report=True, repo_root=repo_root
    )
    if any(err.startswith(("任务目录不能为符号链接", "任务目录不存在", "缺少必需文件:")) for err in errors):
        return errors

    # 5. 05-e2e-report.md 确定性逐字节核对与全 PASS 校验
    if not has_acc_errors:
        expected_report, report_errors, all_pass = task_contract.render_e2e_report(
            task_dir, repo_root=repo_root
        )
        errors.extend(report_errors)
        if expected_report is not None:
            actual_report = (task_dir / "05-e2e-report.md").read_text(encoding="utf-8")
            if actual_report != expected_report:
                errors.append(
                    "05-e2e-report.md 与 scripts/generate-e2e-report.py 生成结果不一致（疑似手改或证据/验收表已更新）"
                )
            if not report_errors and not all_pass:
                errors.append("存在未通过（FAIL）的验收项，不能合入")

    return errors


def run_git_diff_status(base: str, head: str, repo_root: Path) -> List[Tuple[str, str]]:
    proc = subprocess.run(
        ["git", "diff", "--name-status", "--no-renames", "-z", f"{base}...{head}"],
        cwd=repo_root,
        check=True,
        capture_output=True,
        text=True,
    )
    tokens = [tok for tok in proc.stdout.split("\0") if tok]
    entries: List[Tuple[str, str]] = []
    idx = 0
    while idx < len(tokens):
        status = tokens[idx]
        code = status[0] if status else "M"
        if code in {"R", "C"} and idx + 2 < len(tokens):
            entries.append(("D", tokens[idx + 1]))
            entries.append(("A", tokens[idx + 2]))
            idx += 3
        elif idx + 1 < len(tokens):
            entries.append((code, tokens[idx + 1]))
            idx += 2
        else:
            break
    return entries


def _is_active_delivery_task(file_statuses: Dict[str, str]) -> bool:
    if file_statuses.get("04-acceptance.md") == "A" and file_statuses.get("05-e2e-report.md") == "A":
        return True
    report_refreshed = file_statuses.get("05-e2e-report.md") in {"A", "M"}
    evidence_refreshed = (
        file_statuses.get("evidence/e2e-results.json") in {"A", "M"}
        or file_statuses.get("evidence/manual-signoff.json") in {"A", "M"}
    )
    return report_refreshed and evidence_refreshed


def cmd_all(repo_root: Path) -> int:
    _, _, exempt_errs = load_custom_exemptions(repo_root)
    if exempt_errs:
        for err in exempt_errs:
            print(f"[FAIL] {err}", file=sys.stderr)
        return 1

    tasks_root = repo_root / "docs" / "tasks"
    if not tasks_root.is_dir():
        print("未找到 docs/tasks 目录，跳过任务校验。")
        return 0

    dup_errs = find_duplicate_task_numbers(tasks_root)
    if dup_errs:
        for err in dup_errs:
            print(f"[FAIL] {err}", file=sys.stderr)
        return 1

    task_dirs = sorted(
        p
        for p in tasks_root.iterdir()
        if (p.is_dir() or p.is_symlink()) and not p.name.startswith(".")
    )
    if not task_dirs:
        print("docs/tasks/ 暂无归档任务目录，校验通过。")
        return 0

    return _verify_task_list(task_dirs, repo_root)


def cmd_single(task_dir: Path, preflight_only: bool = False) -> int:
    errs = (
        task_contract.validate_task_docs(task_dir, require_report=False)[0]
        if preflight_only
        else verify_task(task_dir)
    )
    if errs:
        print(f"[FAIL] {task_dir}", file=sys.stderr)
        for err in errs:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print(f"[PASS] {task_dir}")
    return 0


def cmd_check_title(title: str) -> int:
    err = task_contract.validate_pr_title(title)
    if err:
        print(f"[FAIL] {err}", file=sys.stderr)
        return 1
    print(f"[PASS] PR 标题校验通过: {title.strip()}")
    return 0


def cmd_pr_gate(repo_root: Path, base: str, head: str, labels_csv: str) -> int:
    extra_exact, extra_prefixes, exempt_errs = load_custom_exemptions(repo_root)
    if exempt_errs:
        for err in exempt_errs:
            print(f"[FAIL] {err}", file=sys.stderr)
        return 1

    labels = {label.strip() for label in labels_csv.split(",") if label.strip()}
    matched_exempt = sorted(labels & EXEMPT_LABELS)

    diff_entries = run_git_diff_status(base, head, repo_root)
    if not diff_entries:
        print("PR 无文件变更，跳过任务文档门禁。")
        return 0

    task_statuses: Dict[str, Dict[str, str]] = {}
    non_exempt_files: List[str] = []
    for status, path in diff_entries:
        parsed_task = extract_task_subpath(path)
        if parsed_task is not None:
            task_name, inner = parsed_task
            task_statuses.setdefault(task_name, {})[inner] = status
        elif not is_exempt_path(path, extra_exact, extra_prefixes):
            non_exempt_files.append(path)

    touched_tasks = sorted(task_statuses.keys())
    deleted_required: List[str] = []
    for task_name in touched_tasks:
        statuses = task_statuses[task_name]
        for req_name in REQUIRED_FILES:
            if statuses.get(req_name) == "D":
                deleted_required.append(f"docs/tasks/{task_name}/{req_name}")
    if deleted_required:
        print("[FAIL] 禁止在 PR 中删除已归档任务的必需文档:", file=sys.stderr)
        for item in deleted_required:
            print(f"  - {item}", file=sys.stderr)
        return 1

    dup_errs = find_duplicate_task_numbers(repo_root / "docs" / "tasks")
    if dup_errs:
        for err in dup_errs:
            print(f"[FAIL] {err}", file=sys.stderr)
        return 1

    if touched_tasks:
        verify_rc = _verify_task_list(
            [repo_root / "docs" / "tasks" / name for name in touched_tasks], repo_root
        )
        if verify_rc != 0:
            return verify_rc

    if matched_exempt:
        print(f"PR 命中豁免标签 ({', '.join(matched_exempt)})，跳过非豁免文件的任务关联要求。")
        return 0

    if not non_exempt_files and not touched_tasks:
        print("PR 仅修改豁免文档/发版元数据，跳过任务文档强制门禁。")
        return 0

    if non_exempt_files:
        active_tasks = [
            name for name in touched_tasks if _is_active_delivery_task(task_statuses[name])
        ]
        if not active_tasks:
            if not touched_tasks:
                print(
                    "[FAIL] PR 变更了非豁免文件，但未关联任何任务目录 docs/tasks/<id>-<slug>/:",
                    file=sys.stderr,
                )
            else:
                print(
                    "[FAIL] PR 变更了非豁免文件，但仅触碰了历史归档任务文档，未新建任务或刷新 05-e2e-report.md 与 evidence/ 结果清单:",
                    file=sys.stderr,
                )
            for path in non_exempt_files[:20]:
                print(f"  - {path}", file=sys.stderr)
            if len(non_exempt_files) > 20:
                print(f"  ... 以及另外 {len(non_exempt_files) - 20} 个文件", file=sys.stderr)
            print(
                "请运行 ./scripts/new-task.sh auto <slug> 补齐 01~05 文档与 evidence/（或对返工任务重跑 ./scripts/e2e.sh）；"
                "若属极小豁免改动，请在 PR 说明原因并添加 skip-task-docs 标签。",
                file=sys.stderr,
            )
            return 1

    return 0


def cmd_scaffold_sync(repo_root: Path, upstream_dir: Path, apply_sync: bool) -> int:
    upstream = upstream_dir.resolve()
    if not upstream.is_dir():
        print(f"[FAIL] 上游 AgentScaffold 目录不存在: {upstream}", file=sys.stderr)
        return 1
    if apply_sync and upstream == repo_root:
        print("[FAIL] 上游目录与目标仓库相同，无需同步。", file=sys.stderr)
        return 1

    missing_upstream = [rel for rel in LOCKED_SCAFFOLD_FILES if not (upstream / rel).is_file()]
    if missing_upstream:
        print(f"[FAIL] 上游目录缺少核心锁定文件: {', '.join(missing_upstream)}", file=sys.stderr)
        return 1

    if apply_sync:
        for rel in LOCKED_SCAFFOLD_FILES:
            src = upstream / rel
            dst = repo_root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            if rel in EXECUTABLE_LOCKED_FILES:
                dst.chmod(dst.stat().st_mode | 0o111)
        print(f"[PASS] 已从 {upstream} 同步 {len(LOCKED_SCAFFOLD_FILES)} 个锁定核心文件。")
        return 0

    mismatches: List[str] = []
    for rel in LOCKED_SCAFFOLD_FILES:
        src = upstream / rel
        dst = repo_root / rel
        if not dst.is_file():
            mismatches.append(f"{rel}（本地缺失）")
            continue
        if task_contract.sha256_file(src) != task_contract.sha256_file(dst):
            mismatches.append(f"{rel}（内容不一致）")
            continue
        if rel in EXECUTABLE_LOCKED_FILES and not os.access(dst, os.X_OK):
            mismatches.append(f"{rel}（缺少可执行权限 +x）")

    if mismatches:
        print("[FAIL] 以下核心锁定文件与上游 AgentScaffold 不一致:", file=sys.stderr)
        for item in mismatches:
            print(f"  - {item}", file=sys.stderr)
        return 1

    print(f"[PASS] 全部 {len(LOCKED_SCAFFOLD_FILES)} 个锁定核心文件与上游逐字节一致。")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校验任务文档与 E2E 验收报告一致性")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--all", action="store_true", help="校验 docs/tasks/ 下所有归档任务目录")
    mode.add_argument("--task", help="校验单个任务目录（01~05 + evidence/）")
    mode.add_argument("--preflight", help="执行 E2E 前置快检（仅校验 01~04 状态与覆盖链）")
    mode.add_argument("--pr-gate", action="store_true", help="执行 PR 级任务文档门禁")
    mode.add_argument("--check-title", help="校验 PR 标题是否符合 Conventional Commits")
    mode.add_argument("--check-scaffold", help="核对 12 个核心锁定文件是否与指定上游目录一致")
    mode.add_argument("--sync-scaffold", help="从指定上游目录逐字节同步 12 个核心锁定文件")

    parser.add_argument("--base", help="PR base commit/ref（仅 --pr-gate）")
    parser.add_argument("--head", help="PR head commit/ref（仅 --pr-gate）")
    parser.add_argument("--labels", default="", help="逗号分隔的 PR 标签列表（仅 --pr-gate）")
    parser.add_argument("--repo-root", default=".", help="仓库根目录（默认当前目录）")
    args = parser.parse_args(argv)

    repo_root = Path(args.repo_root).resolve()
    if args.all:
        return cmd_all(repo_root)
    if args.task:
        return cmd_single(Path(args.task), preflight_only=False)
    if args.preflight:
        return cmd_single(Path(args.preflight), preflight_only=True)
    if args.check_title is not None:
        return cmd_check_title(args.check_title)
    if args.check_scaffold:
        return cmd_scaffold_sync(repo_root, Path(args.check_scaffold), apply_sync=False)
    if args.sync_scaffold:
        return cmd_scaffold_sync(repo_root, Path(args.sync_scaffold), apply_sync=True)

    if not args.base or not args.head:
        parser.error("--pr-gate 需要同时提供 --base 与 --head")
    return cmd_pr_gate(repo_root, args.base, args.head, args.labels)


if __name__ == "__main__":
    raise SystemExit(main())
