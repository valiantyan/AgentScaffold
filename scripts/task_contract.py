#!/usr/bin/env python3
"""四阶段任务文档解析、验收契约校验、敏感信息/体积守卫与确定性 E2E 报告渲染共享模块。"""

from __future__ import annotations

from dataclasses import dataclass
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Dict, List, Optional, Sequence, Set, Tuple

TASK_DIR_RE = re.compile(r"^[0-9]{1,6}-[a-z0-9][a-z0-9-]*$")
REQ_ID_RE = re.compile(r"^REQ-\d{2,}$")
TASK_ID_RE = re.compile(r"^TASK-\d{2,}$")
AC_ID_RE = re.compile(r"^AC-\d{2,}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
META_LINE_RE = re.compile(r"^-\s*([A-Za-z][A-Za-z0-9-]*):\s*(.*)$")
CONVENTIONAL_TITLE_RE = re.compile(
    r"^(feat|fix|perf|refactor|docs|style|test|build|ci|chore|revert)"
    r"(\([a-zA-Z0-9._/-]+(?:,[a-zA-Z0-9._/-]+)*\))?!?: \S.*$"
)
ANGLE_PLACEHOLDER_RE = re.compile(r"^<[^<>\r\n]{2,}>$")

PLACEHOLDER_VALUES = {"", "-", "n/a", "na", "tbd", "todo", "无", "待定"}
TEMPLATE_SNIPPETS = (
    "{{TASK_ID}}",
    "<清晰、无歧义",
    "<明确可测",
    "<具体实现步骤",
    "<path/to/file>",
)
PENDING_QUESTIONS_TEMPLATE_MARKER = "确认前必须清空本节"

RESERVED_EVIDENCE_NAMES = {"e2e-results.json", "manual-signoff.json"}
VALID_VERIFY_MODES = {"e2e", "manual"}
VALID_STATUSES = {"PASS", "FAIL"}
PREFLIGHT_REQUIRED_FILES = (
    "01-clarification.md",
    "02-requirements.md",
    "03-execution-plan.md",
    "04-acceptance.md",
)

DEFAULT_MAX_EVIDENCE_FILE_BYTES = 2 * 1024 * 1024  # 2 MiB
DEFAULT_MAX_EVIDENCE_TOTAL_BYTES = 5 * 1024 * 1024  # 5 MiB

# Cross-language signatures that indicate a test runner exited 0 without executing any test.
ZERO_TEST_LOG_RULES = (
    (
        "Go no tests to run",
        re.compile(r"(?i)(?:testing:\s*warning:\s*no tests to run|\[no tests to run\])"),
        None,
    ),
    (
        "Rust running 0 tests",
        re.compile(r"(?im)^\s*running 0 tests\s*$"),
        re.compile(r"(?im)^\s*running [1-9]\d* tests?\s*$"),
    ),
    (
        "Python unittest Ran 0 tests",
        re.compile(r"(?im)^\s*Ran 0 tests in\b"),
        re.compile(r"(?im)^\s*Ran [1-9]\d* tests? in\b"),
    ),
    (
        "Pytest collected 0 items / no tests ran",
        re.compile(r"(?i)\b(?:collected 0 items|no tests ran in)\b"),
        None,
    ),
    (
        "JS/Playwright No tests found",
        re.compile(r"(?im)^\s*no tests found\b"),
        None,
    ),
    (
        "Vitest/Jest 0 passed",
        re.compile(r"(?im)^\s*(?:Test Files|Tests)\s+0 passed\b"),
        re.compile(r"(?im)^\s*Tests\s+[1-9]\d*\s+passed\b"),
    ),
    (
        "Runner executed=0",
        re.compile(r"(?im)\bexecuted=0\b"),
        re.compile(r"(?im)\bexecuted=[1-9]\d*\b"),
    ),
    (
        "JS/Mocha/TAP 0 tests passed",
        re.compile(r"(?im)\b0 (?:tests? passed|passing)\b"),
        re.compile(r"(?im)\b[1-9]\d* (?:tests? passed|passing)\b"),
    ),
    (
        "JUnit/Maven/Gradle Tests run: 0",
        re.compile(r"(?im)\bTests run:\s*0\b"),
        re.compile(r"(?im)\bTests run:\s*[1-9]\d*\b"),
    ),
)

# High-confidence credential signatures (never echo matched secret text in error output).
BUILTIN_SECRET_RULES: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("Private Key Block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----")),
    ("GitHub Token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b")),
    ("GitHub Fine-Grained PAT", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{50,}\b")),
    ("AWS Access Key ID", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("API Secret Key", re.compile(r"\bsk-(?:proj-|ant-api03-)[A-Za-z0-9_-]{32,}\b")),
)

COL_AC_ID = "AC-ID"
COL_REQ_LINK = "关联 REQ"
COL_AC_DESC = "验收标准描述"
COL_VERIFY = "验证方式"
COL_MANUAL_REASON = "人工豁免理由"
EXPECTED_AC_COLUMNS = (COL_AC_ID, COL_REQ_LINK, COL_AC_DESC, COL_VERIFY, COL_MANUAL_REASON)


@dataclass(frozen=True)
class AcceptanceItem:
    ac_id: str
    req_ids: Tuple[str, ...]
    description: str
    verify: str
    manual_reason: str


def _str_field(data: dict, key: str) -> str:
    val = data.get(key)
    return val.strip() if isinstance(val, str) else ""


def is_placeholder(value: str) -> bool:
    return value.strip().lower() in PLACEHOLDER_VALUES


def has_template_placeholder(value: str) -> bool:
    stripped = value.strip()
    if any(snippet in stripped for snippet in TEMPLATE_SNIPPETS):
        return True
    return bool(ANGLE_PLACEHOLDER_RE.match(stripped))


def extract_task_number(task_dir_name: str) -> Optional[int]:
    if not TASK_DIR_RE.match(task_dir_name):
        return None
    return int(task_dir_name.split("-", 1)[0])


def validate_pr_title(title: str) -> Optional[str]:
    cleaned = title.strip()
    if CONVENTIONAL_TITLE_RE.match(cleaned):
        return None
    return (
        f"PR 标题不符合 Conventional Commits 规范: {cleaned!r} "
        "（示例: feat: 支持用户登录 / fix(adb,app): 修复排版与命令 / docs: 更新 README）"
    )


def is_valid_iso_date(value: str) -> bool:
    text = value.strip()
    if not DATE_RE.match(text):
        return False
    try:
        datetime.date.fromisoformat(text)
    except ValueError:
        return False
    return True


def infer_repo_root(task_dir: Path, explicit_root: Optional[Path] = None) -> Optional[Path]:
    if explicit_root is not None:
        return explicit_root.resolve()
    resolved = task_dir.resolve()
    if len(resolved.parents) >= 3 and resolved.parent.name == "tasks" and resolved.parent.parent.name == "docs":
        return resolved.parents[2]
    return None


def _resolve_budget_bytes(env_name: str, default_val: int) -> int:
    raw = os.environ.get(env_name, "").strip()
    if not raw:
        return default_val
    try:
        parsed = int(raw)
        return parsed if parsed > 0 else default_val
    except ValueError:
        return default_val


def load_deny_rules(repo_root: Optional[Path]) -> Tuple[List[Tuple[str, re.Pattern[str]]], List[str]]:
    rules: List[Tuple[str, re.Pattern[str]]] = list(BUILTIN_SECRET_RULES)
    errors: List[str] = []
    if repo_root is None:
        return rules, errors

    candidates = (
        (".agentscaffold-deny", repo_root / ".agentscaffold-deny"),
        (".git/info/agentscaffold-deny", repo_root / ".git" / "info" / "agentscaffold-deny"),
    )
    for display_name, path in candidates:
        if not path.is_file():
            continue
        for lineno, raw_line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
            stripped = raw_line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if "::" in stripped:
                label_part, pattern_part = stripped.split("::", 1)
                label = label_part.strip() or f"{display_name}:L{lineno}"
                pattern_str = pattern_part.strip()
            else:
                label = f"{display_name}:L{lineno}"
                pattern_str = stripped
            if not pattern_str:
                errors.append(f"{display_name} 第 {lineno} 行缺少正则表达式")
                continue
            try:
                rules.append((label, re.compile(pattern_str)))
            except re.error as exc:
                errors.append(f"{display_name} 第 {lineno} 行禁用词正则无效 ({exc})")
    return rules, errors


def scan_sensitive_text(text: str, rules: Sequence[Tuple[str, re.Pattern[str]]]) -> Optional[str]:
    for label, rx in rules:
        if rx.search(text):
            return label
    return None


def scan_sensitive_file(path: Path, rules: Sequence[Tuple[str, re.Pattern[str]]]) -> Optional[str]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    return scan_sensitive_text(text, rules)


def parse_metadata(text: str) -> Dict[str, str]:
    """解析文档顶部连续的 `- Key: Value` 元数据行。"""
    meta: Dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            if meta:
                break
            continue
        match = META_LINE_RE.match(line)
        if not match:
            break
        meta[match.group(1)] = match.group(2).strip()
    return meta


def _split_table_row(line: str) -> List[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|") and not stripped.endswith(r"\|"):
        stripped = stripped[:-1]
    return [cell.strip().replace(r"\|", "|") for cell in re.split(r"(?<!\\)\|", stripped)]


def _is_separator_row(cells: List[str]) -> bool:
    return bool(cells) and all(bool(re.fullmatch(r":?-{3,}:?", cell)) for cell in cells)


def parse_table(text: str, heading: str) -> Tuple[List[str], List[Dict[str, str]], Optional[str]]:
    """解析指定 `## <heading>` 小节下的首个 Markdown 管道表格。"""
    lines = text.splitlines()
    target = f"## {heading}"
    start_idx = next((idx + 1 for idx, line in enumerate(lines) if line.strip() == target), None)
    if start_idx is None:
        return [], [], f"缺少章节 '## {heading}'"

    table_lines: List[str] = []
    for raw_line in lines[start_idx:]:
        stripped = raw_line.strip()
        if stripped.startswith("## ") and not table_lines:
            break
        if stripped.startswith("|"):
            table_lines.append(stripped)
        elif table_lines:
            break

    if len(table_lines) < 2:
        return [], [], f"章节 '## {heading}' 下缺少有效的 Markdown 表格"

    headers = _split_table_row(table_lines[0])
    sep_cells = _split_table_row(table_lines[1])
    if len(sep_cells) != len(headers) or not _is_separator_row(sep_cells):
        return [], [], f"章节 '## {heading}' 的表格分隔行格式无效"

    rows: List[Dict[str, str]] = []
    for offset, line in enumerate(table_lines[2:], start=1):
        cells = _split_table_row(line)
        if len(cells) != len(headers):
            return [], [], f"章节 '## {heading}' 第 {offset} 行列数({len(cells)})与表头({len(headers)})不一致"
        rows.append(dict(zip(headers, cells)))
    return headers, rows, None


def parse_req_ids(cell: str) -> Tuple[List[str], Optional[str]]:
    tokens = [tok.strip() for tok in re.split(r"[,，\s]+", cell.strip()) if tok.strip()]
    if not tokens:
        return [], "未填写关联 REQ 编号"
    invalid = [tok for tok in tokens if not REQ_ID_RE.match(tok)]
    if invalid:
        return [], f"非法 REQ 编号: {', '.join(invalid)}"
    return sorted(set(tokens)), None


def load_acceptance_items(path: Path, heading: str) -> Tuple[List[AcceptanceItem], List[str]]:
    errors: List[str] = []
    if not path.is_file():
        return [], [f"缺少文件: {path.name}"]

    text = path.read_text(encoding="utf-8")
    headers, rows, table_err = parse_table(text, heading)
    if table_err:
        return [], [f"{path.name}: {table_err}"]

    if tuple(headers) != EXPECTED_AC_COLUMNS:
        return [], [
            f"{path.name} 章节 '## {heading}' 表头不匹配，期望: {list(EXPECTED_AC_COLUMNS)}，实际: {headers}"
        ]

    if not rows:
        return [], [f"{path.name} 章节 '## {heading}' 至少需要一条 AC 条目"]

    items: List[AcceptanceItem] = []
    seen_ids = set()
    for idx, row in enumerate(rows, start=1):
        ac_id = row[COL_AC_ID]
        if not AC_ID_RE.match(ac_id):
            errors.append(f"{path.name} 第 {idx} 行 AC-ID 格式无效: '{ac_id}'")
            continue
        if ac_id in seen_ids:
            errors.append(f"{path.name} 存在重复 AC-ID: {ac_id}")
            continue
        seen_ids.add(ac_id)

        req_ids, req_err = parse_req_ids(row[COL_REQ_LINK])
        if req_err:
            errors.append(f"{path.name} {ac_id}: {req_err}")
            continue

        description = row[COL_AC_DESC]
        if not description:
            errors.append(f"{path.name} {ac_id}: 验收标准描述不能为空")
            continue
        if has_template_placeholder(description):
            errors.append(f"{path.name} {ac_id}: 验收标准描述不能保留模板占位符 '{description}'")
            continue

        verify = row[COL_VERIFY].strip().lower()
        if verify not in VALID_VERIFY_MODES:
            errors.append(f"{path.name} {ac_id}: 验证方式仅允许 e2e 或 manual，收到 '{row[COL_VERIFY]}'")
            continue

        manual_reason = row[COL_MANUAL_REASON].strip()
        if verify == "manual":
            if is_placeholder(manual_reason) or has_template_placeholder(manual_reason):
                errors.append(f"{path.name} {ac_id}: manual 条目必须填写非占位的人工豁免理由")
                continue
        elif not manual_reason:
            manual_reason = "-"

        items.append(
            AcceptanceItem(
                ac_id=ac_id,
                req_ids=tuple(req_ids),
                description=description,
                verify=verify,
                manual_reason=manual_reason,
            )
        )

    return items, errors


def _check_approval_meta(
    filename: str,
    meta: Dict[str, str],
    expected_status: str,
    by_key: str,
    at_key: str,
    errors: List[str],
) -> None:
    if meta.get("Status") != expected_status:
        errors.append(f"{filename} 状态必须为 {expected_status}，当前: '{meta.get('Status', '')}'")
    if is_placeholder(meta.get(by_key, "")):
        errors.append(f"{filename} 缺少有效的 {by_key}")
    if not is_valid_iso_date(meta.get(at_key, "")):
        errors.append(f"{filename} {at_key} 须为有效日期 YYYY-MM-DD，当前: '{meta.get(at_key, '')}'")


def _check_task_id_meta(filename: str, meta: Dict[str, str], task_name: str, errors: List[str]) -> None:
    if meta.get("Task-ID") != task_name:
        errors.append(f"{filename} Task-ID 必须与目录名 '{task_name}' 一致，当前: '{meta.get('Task-ID', '')}'")


def validate_task_docs(
    task_dir: Path,
    require_report: bool = False,
    repo_root: Optional[Path] = None,
) -> Tuple[List[str], List[AcceptanceItem], bool]:
    """校验 01~04 任务契约文档（状态、覆盖链、占位符与敏感词），返回 (errors, acc_items, has_acc_parse_errors)。"""
    errors: List[str] = []
    if task_dir.is_symlink():
        return [f"任务目录不能为符号链接: {task_dir}"], [], True
    if not task_dir.is_dir():
        return [f"任务目录不存在: {task_dir}"], [], True

    task_name = task_dir.resolve().name
    if not TASK_DIR_RE.match(task_name):
        errors.append(f"任务目录名 '{task_name}' 不符合 <id>-<slug> 规范")

    req_files = (*PREFLIGHT_REQUIRED_FILES, "05-e2e-report.md") if require_report else PREFLIGHT_REQUIRED_FILES
    missing = [name for name in req_files if not (task_dir / name).is_file()]
    if missing:
        errors.extend(f"缺少必需文件: {name}" for name in missing)
        return errors, [], True

    resolved_root = infer_repo_root(task_dir, repo_root)
    deny_rules, deny_errs = load_deny_rules(resolved_root)
    errors.extend(deny_errs)

    for doc_name in PREFLIGHT_REQUIRED_FILES:
        doc_text = (task_dir / doc_name).read_text(encoding="utf-8")
        if "{{TASK_ID}}" in doc_text:
            errors.append(f"{doc_name} 存在未替换模板占位符 '{{{{TASK_ID}}}}'")
        hit = scan_sensitive_text(doc_text, deny_rules)
        if hit is not None:
            errors.append(f"{doc_name} 命中敏感信息或禁用词规则（{hit}）")

    # 1. 01-clarification.md 人工确认检查
    clar_text = (task_dir / "01-clarification.md").read_text(encoding="utf-8")
    clar_meta = parse_metadata(clar_text)
    _check_task_id_meta("01-clarification.md", clar_meta, task_name, errors)
    _check_approval_meta("01-clarification.md", clar_meta, "Confirmed", "Confirmed-By", "Confirmed-At", errors)
    if PENDING_QUESTIONS_TEMPLATE_MARKER in clar_text:
        errors.append("01-clarification.md '## 待决问题' 仍保留未清空的模板占位文本")

    # 2. 02-requirements.md 人工冻结与 REQ/AC 校验
    req_path = task_dir / "02-requirements.md"
    req_text = req_path.read_text(encoding="utf-8")
    req_meta = parse_metadata(req_text)
    _check_task_id_meta("02-requirements.md", req_meta, task_name, errors)
    _check_approval_meta("02-requirements.md", req_meta, "Approved", "Approved-By", "Approved-At", errors)

    req_headers, req_rows, req_table_err = parse_table(req_text, "需求清单")
    req_ids: Set[str] = set()
    if req_table_err:
        errors.append(f"02-requirements.md: {req_table_err}")
    elif "REQ-ID" not in req_headers or "需求描述" not in req_headers:
        errors.append(f"02-requirements.md 需求清单表头必须包含 REQ-ID 与 需求描述，实际: {req_headers}")
    elif not req_rows:
        errors.append("02-requirements.md 需求清单至少需要一条 REQ 条目")
    else:
        for idx, row in enumerate(req_rows, start=1):
            rid = row["REQ-ID"]
            if not REQ_ID_RE.match(rid):
                errors.append(f"02-requirements.md 第 {idx} 行 REQ-ID 格式无效: '{rid}'")
                continue
            if rid in req_ids:
                errors.append(f"02-requirements.md 存在重复 REQ-ID: {rid}")
                continue
            desc = row["需求描述"]
            if not desc:
                errors.append(f"02-requirements.md {rid}: 需求描述不能为空")
                continue
            if has_template_placeholder(desc):
                errors.append(f"02-requirements.md {rid}: 需求描述不能保留模板占位符 '{desc}'")
                continue
            req_ids.add(rid)

    req_ac_items, req_ac_errors = load_acceptance_items(req_path, "验收标准")
    errors.extend(req_ac_errors)

    if req_ids and req_ac_items:
        covered_by_ac: Set[str] = set()
        for item in req_ac_items:
            unknown = set(item.req_ids) - req_ids
            if unknown:
                errors.append(
                    f"02-requirements.md {item.ac_id} 引用了不存在的 REQ: {', '.join(sorted(unknown))}"
                )
            covered_by_ac.update(item.req_ids)
        uncovered = sorted(req_ids - covered_by_ac)
        if uncovered:
            errors.append(f"02-requirements.md 以下 REQ 未被任何 AC 覆盖: {', '.join(uncovered)}")

    # 3. 03-execution-plan.md TASK->REQ 覆盖检查
    exec_text = (task_dir / "03-execution-plan.md").read_text(encoding="utf-8")
    _check_task_id_meta("03-execution-plan.md", parse_metadata(exec_text), task_name, errors)
    exec_headers, exec_rows, exec_table_err = parse_table(exec_text, "执行步骤")
    if exec_table_err:
        errors.append(f"03-execution-plan.md: {exec_table_err}")
    elif "TASK-ID" not in exec_headers or "关联 REQ" not in exec_headers:
        errors.append(f"03-execution-plan.md 执行步骤表头必须包含 TASK-ID 与 关联 REQ，实际: {exec_headers}")
    elif not exec_rows:
        errors.append("03-execution-plan.md 执行步骤至少需要一条 TASK 条目")
    else:
        seen_tasks: Set[str] = set()
        covered_by_task: Set[str] = set()
        for idx, row in enumerate(exec_rows, start=1):
            tid = row["TASK-ID"]
            if not TASK_ID_RE.match(tid):
                errors.append(f"03-execution-plan.md 第 {idx} 行 TASK-ID 格式无效: '{tid}'")
                continue
            if tid in seen_tasks:
                errors.append(f"03-execution-plan.md 存在重复 TASK-ID: {tid}")
                continue
            seen_tasks.add(tid)
            if "执行内容" in row and (not row["执行内容"] or has_template_placeholder(row["执行内容"])):
                errors.append(f"03-execution-plan.md {tid}: 执行内容为空或保留了模板占位符")
            if "涉及文件" in row and has_template_placeholder(row["涉及文件"]):
                errors.append(f"03-execution-plan.md {tid}: 涉及文件不能保留模板占位符 '{row['涉及文件']}'")
            linked, link_err = parse_req_ids(row["关联 REQ"])
            if link_err:
                errors.append(f"03-execution-plan.md {tid}: {link_err}")
                continue
            if req_ids:
                unknown = set(linked) - req_ids
                if unknown:
                    errors.append(
                        f"03-execution-plan.md {tid} 引用了不存在的 REQ: {', '.join(sorted(unknown))}"
                    )
            covered_by_task.update(linked)
        if req_ids:
            uncovered_tasks = sorted(req_ids - covered_by_task)
            if uncovered_tasks:
                errors.append(
                    f"03-execution-plan.md 以下 REQ 未被任何 TASK 覆盖: {', '.join(uncovered_tasks)}"
                )

    # 4. 04-acceptance.md 冻结状态与 02-requirements.md 严格一致
    acc_path = task_dir / "04-acceptance.md"
    acc_text = acc_path.read_text(encoding="utf-8")
    acc_meta = parse_metadata(acc_text)
    _check_task_id_meta("04-acceptance.md", acc_meta, task_name, errors)
    if acc_meta.get("Status") not in {"Frozen", "Approved"}:
        errors.append(
            f"04-acceptance.md 状态必须为 Frozen 或 Approved，当前: '{acc_meta.get('Status', '')}'"
        )

    acc_items, acc_errors = load_acceptance_items(acc_path, "验收清单")
    errors.extend(acc_errors)

    if req_ac_items and acc_items:
        req_map = {item.ac_id: item for item in req_ac_items}
        acc_map = {item.ac_id: item for item in acc_items}
        if req_map != acc_map:
            missing_in_acc = sorted(set(req_map) - set(acc_map))
            extra_in_acc = sorted(set(acc_map) - set(req_map))
            changed = sorted(aid for aid in (set(req_map) & set(acc_map)) if req_map[aid] != acc_map[aid])
            if missing_in_acc:
                errors.append(f"04-acceptance.md 缺失了 02 中的验收项: {', '.join(missing_in_acc)}")
            if extra_in_acc:
                errors.append(f"04-acceptance.md 多出了未在 02 冻结的验收项: {', '.join(extra_in_acc)}")
            if changed:
                errors.append(
                    f"04-acceptance.md 以下验收项与 02-requirements.md 不一致（描述/关联 REQ/验证方式/豁免理由）: {', '.join(changed)}"
                )

    return errors, acc_items, bool(acc_errors)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resolve_safe_evidence(task_dir: Path, raw_rel: str, label: str) -> Tuple[Optional[Path], Optional[str]]:
    rel_text = raw_rel.strip()
    if not rel_text:
        return None, f"{label}: 证据文件路径不能为空"
    rel_path = Path(rel_text)
    if rel_path.is_absolute():
        return None, f"{label}: 禁止使用绝对路径 '{rel_text}'"
    if ".." in rel_path.parts:
        return None, f"{label}: 禁止使用上级目录跳转路径 '{rel_text}'"

    evidence_root = task_dir.resolve() / "evidence"
    candidate = (task_dir / rel_path).resolve()
    try:
        rel_inside = candidate.relative_to(evidence_root)
    except ValueError:
        return None, f"{label}: 证据文件必须位于 evidence/ 目录内 '{rel_text}'"

    if len(rel_inside.parts) == 1 and rel_inside.name in RESERVED_EVIDENCE_NAMES:
        return None, f"{label}: 禁止将结果清单文件本身作为证据 '{rel_text}'"
    if not candidate.is_file():
        return None, f"{label}: 证据文件不存在 '{rel_text}'"
    if candidate.stat().st_size == 0:
        return None, f"{label}: 证据文件为空 '{rel_text}'"
    return candidate, None


def _load_json_dict(path: Path, label: str) -> Tuple[Optional[dict], Optional[str]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, f"{label}: JSON 解析失败 ({exc})"
    if not isinstance(data, dict):
        return None, f"{label}: JSON 顶层必须是对象"
    return data, None


def _load_result_map(
    json_path: Path,
    mode: str,
    expected: bool,
    ac_map: Dict[str, AcceptanceItem],
    errors: List[str],
) -> Tuple[Optional[dict], Dict[str, dict]]:
    results: Dict[str, dict] = {}
    filename = json_path.name
    if not expected:
        if json_path.is_file():
            errors.append(f"04-acceptance.md 无 {mode} 条目，但存在多余的 evidence/{filename}")
        return None, results

    if not json_path.is_file():
        errors.append(f"缺少 evidence/{filename}")
        return None, results

    data, err = _load_json_dict(json_path, f"evidence/{filename}")
    if err or data is None:
        if err:
            errors.append(err)
        return None, results

    raw_results = data.get("results")
    if not isinstance(raw_results, list):
        errors.append(f"evidence/{filename} 字段 results 必须是数组")
        return data, results

    for idx, entry in enumerate(raw_results, start=1):
        if not isinstance(entry, dict):
            errors.append(f"{filename} 第 {idx} 项必须是对象")
            continue
        ac_id = _str_field(entry, "ac_id")
        if ac_id not in ac_map:
            errors.append(f"{filename} 包含未在 04-acceptance.md 登记的 AC-ID: '{ac_id}'")
            continue
        if ac_map[ac_id].verify != mode:
            errors.append(f"{filename} 不应包含非 {mode} 条目: {ac_id}")
            continue
        if ac_id in results:
            errors.append(f"{filename} 存在重复结果: {ac_id}")
            continue
        results[ac_id] = entry
    return data, results


def _collapse_ws(text: str) -> str:
    return re.sub(r"[\r\n]+", " ", text).strip()


def _md_escape(text: str) -> str:
    return _collapse_ws(text).replace("|", "\\|")


def detect_zero_test_log(path: Path) -> Optional[str]:
    """检测文本日志是否命中常见测试运行器的 0 用例空跑特征。"""
    text = path.read_text(encoding="utf-8", errors="replace")
    for label, zero_re, positive_re in ZERO_TEST_LOG_RULES:
        if zero_re.search(text) and (positive_re is None or not positive_re.search(text)):
            return label
    return None


def _record_evidence(
    task_dir: Path,
    ac_id: str,
    raw_rel: str,
    errors: List[str],
    evidence_rows: List[str],
    deny_rules: Sequence[Tuple[str, re.Pattern[str]]],
    max_file_bytes: int,
    check_zero_test: bool = False,
) -> str:
    ev_path, path_err = resolve_safe_evidence(task_dir, raw_rel, ac_id)
    if path_err or ev_path is None:
        if path_err:
            errors.append(path_err)
        return f"`{_md_escape(raw_rel or '-')}` (无效)"

    norm_rel = Path(raw_rel).as_posix()
    file_size = ev_path.stat().st_size
    if file_size > max_file_bytes:
        errors.append(
            f"{ac_id}: 证据文件 '{norm_rel}' 大小 ({file_size} B) 超过单文件预算上限 ({max_file_bytes} B)"
        )

    secret_hit = scan_sensitive_file(ev_path, deny_rules)
    if secret_hit is not None:
        errors.append(f"{ac_id}: 证据文件 '{norm_rel}' 命中敏感信息或禁用词规则（{secret_hit}）")

    if check_zero_test:
        zero_reason = detect_zero_test_log(ev_path)
        if zero_reason is not None:
            errors.append(
                f"{ac_id}: 证据日志 '{norm_rel}' 命中 0 用例空跑特征（{zero_reason}），禁止记为 PASS"
            )
    evidence_rows.append(f"| {ac_id} | `{norm_rel}` | {file_size} | `{sha256_file(ev_path)}` |")
    return f"`{norm_rel}`"


def render_e2e_report(task_dir: Path, repo_root: Optional[Path] = None) -> Tuple[Optional[str], List[str], bool]:
    """根据 `04-acceptance.md` 与 `evidence/` 确定性渲染 `05-e2e-report.md`。"""
    acceptance_path = task_dir / "04-acceptance.md"
    items, parse_errors = load_acceptance_items(acceptance_path, "验收清单")
    if parse_errors:
        return None, parse_errors, False

    errors: List[str] = []
    resolved_root = infer_repo_root(task_dir, repo_root)
    deny_rules, deny_errs = load_deny_rules(resolved_root)
    errors.extend(deny_errs)

    max_file_bytes = _resolve_budget_bytes(
        "AGENTSCAFFOLD_MAX_EVIDENCE_FILE_BYTES", DEFAULT_MAX_EVIDENCE_FILE_BYTES
    )
    max_total_bytes = _resolve_budget_bytes(
        "AGENTSCAFFOLD_MAX_EVIDENCE_TOTAL_BYTES", DEFAULT_MAX_EVIDENCE_TOTAL_BYTES
    )

    evidence_dir = task_dir / "evidence"
    if evidence_dir.is_dir() and not evidence_dir.is_symlink():
        total_bytes = 0
        for child in sorted(evidence_dir.rglob("*")):
            if child.is_file() and not child.is_symlink():
                total_bytes += child.stat().st_size
                if child.name in RESERVED_EVIDENCE_NAMES:
                    json_hit = scan_sensitive_file(child, deny_rules)
                    if json_hit is not None:
                        errors.append(
                            f"evidence/{child.name} 命中敏感信息或禁用词规则（{json_hit}）"
                        )
        if total_bytes > max_total_bytes:
            errors.append(
                f"evidence/ 目录总大小 ({total_bytes} B) 超过单任务预算上限 ({max_total_bytes} B)"
            )

    ac_map = {item.ac_id: item for item in items}
    has_e2e = any(item.verify == "e2e" for item in items)
    has_manual = any(item.verify == "manual" for item in items)

    e2e_data, e2e_results = _load_result_map(
        task_dir / "evidence" / "e2e-results.json", "e2e", has_e2e, ac_map, errors
    )
    _, manual_results = _load_result_map(
        task_dir / "evidence" / "manual-signoff.json", "manual", has_manual, ac_map, errors
    )

    if not has_e2e:
        runner, command, executed_at = "manual", "-", "N/A (仅人工验收)"
    elif e2e_data is None:
        runner, command, executed_at = "MISSING", "MISSING", "MISSING"
    else:
        meta_vals = {}
        for field in ("runner", "command", "executed_at"):
            val = _str_field(e2e_data, field)
            if not val:
                errors.append(f"evidence/e2e-results.json 缺少非空字段 {field}")
                val = "MISSING"
            meta_vals[field] = val
        runner, command, executed_at = meta_vals["runner"], meta_vals["command"], meta_vals["executed_at"]

    alignment_rows: List[str] = []
    evidence_rows: List[str] = []
    counts = {"PASS": 0, "FAIL": 0, "MISSING": 0}

    for item in items:
        reqs = ", ".join(item.req_ids)
        entry = (e2e_results if item.verify == "e2e" else manual_results).get(item.ac_id)
        if entry is None:
            label = "E2E 执行结果" if item.verify == "e2e" else "人工验收签收记录"
            errors.append(f"{item.ac_id}: 缺少{label}")
            counts["MISSING"] += 1
            alignment_rows.append(
                f"| {item.ac_id} | {reqs} | {_md_escape(item.description)} | {item.verify} | MISSING | - | 缺少{label} |"
            )
            continue

        status = _str_field(entry, "status").upper()
        if status not in VALID_STATUSES:
            errors.append(f"{item.ac_id}: 非法状态 '{entry.get('status')}'（仅允许 PASS/FAIL）")
            status = "INVALID"
            counts["MISSING"] += 1
        else:
            counts[status] += 1

        if item.verify == "e2e":
            ev_rel = _str_field(entry, "log")
            detail = _str_field(entry, "summary") or "-"
        else:
            verified_by = _str_field(entry, "verified_by")
            verified_at = _str_field(entry, "verified_at")
            if is_placeholder(verified_by):
                errors.append(f"{item.ac_id}: manual 签收缺少有效 verified_by")
            if not is_valid_iso_date(verified_at):
                errors.append(f"{item.ac_id}: manual 签收 verified_at 须为有效日期 YYYY-MM-DD，收到 '{verified_at}'")
            ev_rel = _str_field(entry, "evidence")
            summary_text = _str_field(entry, "summary")
            detail = f"签收: {verified_by} ({verified_at})"
            if summary_text:
                detail = f"{detail}; {summary_text}"

        evidence_cell = _record_evidence(
            task_dir,
            item.ac_id,
            ev_rel,
            errors,
            evidence_rows,
            deny_rules=deny_rules,
            max_file_bytes=max_file_bytes,
            check_zero_test=(item.verify == "e2e" and status == "PASS"),
        )
        alignment_rows.append(
            f"| {item.ac_id} | {reqs} | {_md_escape(item.description)} | {item.verify} | {status} | {evidence_cell} | {_md_escape(detail)} |"
        )

    total = len(items)
    all_pass = not errors and counts["FAIL"] == 0 and counts["MISSING"] == 0 and counts["PASS"] == total
    overall = "PASS" if all_pass else "FAIL"
    task_name = task_dir.resolve().name

    report_lines = [
        f"# 05 E2E 验收报告（{task_name}）",
        "",
        "> 本文件由 `scripts/generate-e2e-report.py` 根据 `04-acceptance.md` 与 `evidence/` 自动生成，**严禁手工编辑**。",
        "",
        "## 执行摘要",
        "",
        f"- Overall: **{overall}**",
        f"- Total: {total} | Passed: {counts['PASS']} | Failed: {counts['FAIL']} | Missing: {counts['MISSING']}",
        f"- Runner: `{_collapse_ws(runner)}`",
        f"- Command: `{_collapse_ws(command)}`",
        f"- Executed-At: `{_collapse_ws(executed_at)}`",
        f"- Acceptance-SHA256: `{sha256_file(acceptance_path)}`",
        "",
        "## 验收项与 E2E 结果对照表",
        "",
        "| AC-ID | 关联 REQ | 验收标准描述 | 验证方式 | 状态 | 证据文件 | 摘要 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
        *alignment_rows,
        "",
        "## 证据文件清单（SHA-256）",
        "",
        "| AC-ID | 文件路径 | 字节数 | SHA-256 |",
        "| --- | --- | --- | --- |",
        *(evidence_rows if evidence_rows else ["| - | - | 0 | - |"]),
        "",
    ]

    return "\n".join(report_lines), errors, all_pass
