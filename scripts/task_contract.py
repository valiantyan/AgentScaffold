#!/usr/bin/env python3
"""四阶段任务文档解析、验收契约校验与确定性 E2E 报告渲染共享模块。"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
from typing import Dict, List, Optional, Tuple

TASK_DIR_RE = re.compile(r"^[0-9]{1,6}-[a-z0-9][a-z0-9-]*$")
REQ_ID_RE = re.compile(r"^REQ-\d{2,}$")
TASK_ID_RE = re.compile(r"^TASK-\d{2,}$")
AC_ID_RE = re.compile(r"^AC-\d{2,}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
META_LINE_RE = re.compile(r"^-\s*([A-Za-z][A-Za-z0-9-]*):\s*(.*)$")

PLACEHOLDER_VALUES = {"", "-", "n/a", "na", "tbd", "todo", "无", "待定"}
VALID_VERIFY_MODES = {"e2e", "manual"}
VALID_STATUSES = {"PASS", "FAIL"}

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

    def canonical_key(self) -> Tuple[str, Tuple[str, ...], str, str, str]:
        return (
            self.ac_id,
            tuple(sorted(self.req_ids)),
            self.description,
            self.verify,
            self.manual_reason,
        )


def is_placeholder(value: str) -> bool:
    return value.strip().lower() in PLACEHOLDER_VALUES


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
        key, val = match.group(1), match.group(2).strip()
        meta[key] = val
    return meta


def _split_table_row(line: str) -> List[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def _is_separator_row(cells: List[str]) -> bool:
    if not cells:
        return False
    return all(bool(re.fullmatch(r":?-{3,}:?", cell)) for cell in cells)


def parse_table(text: str, heading: str) -> Tuple[List[str], List[Dict[str, str]], Optional[str]]:
    """解析指定 `## <heading>` 小节下的首个 Markdown 管道表格。"""
    lines = text.splitlines()
    target = f"## {heading}"
    start_idx: Optional[int] = None
    for idx, raw_line in enumerate(lines):
        if raw_line.strip() == target:
            start_idx = idx + 1
            break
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
    deduped = sorted(set(tokens))
    return deduped, None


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

        verify = row[COL_VERIFY].strip().lower()
        if verify not in VALID_VERIFY_MODES:
            errors.append(f"{path.name} {ac_id}: 验证方式仅允许 e2e 或 manual，收到 '{row[COL_VERIFY]}'")
            continue

        manual_reason = row[COL_MANUAL_REASON].strip()
        if verify == "manual":
            if is_placeholder(manual_reason):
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

    root = task_dir.resolve()
    candidate = (task_dir / rel_path).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None, f"{label}: 证据路径越界到任务目录之外 '{rel_text}'"

    if not candidate.is_file():
        return None, f"{label}: 证据文件不存在 '{rel_text}'"
    if candidate.stat().st_size == 0:
        return None, f"{label}: 证据文件为空 '{rel_text}'"
    return candidate, None


def _load_json_dict(path: Path, label: str) -> Tuple[Optional[dict], Optional[str]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"{label}: JSON 解析失败 ({exc})"
    if not isinstance(data, dict):
        return None, f"{label}: JSON 顶层必须是对象"
    return data, None


def _md_escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def render_e2e_report(task_dir: Path) -> Tuple[Optional[str], List[str], bool]:
    """根据 `04-acceptance.md` 与 `evidence/` 确定性渲染 `05-e2e-report.md`。

    返回 `(report_markdown, errors, all_pass)`。
    `report_markdown` 在结构可解析时仍会生成（用于查看 FAIL 报告）；若基础契约损坏则返回 None。
    """
    acceptance_path = task_dir / "04-acceptance.md"
    items, parse_errors = load_acceptance_items(acceptance_path, "验收清单")
    if parse_errors:
        return None, parse_errors, False

    errors: List[str] = []
    ac_map = {item.ac_id: item for item in items}
    e2e_expected = {item.ac_id for item in items if item.verify == "e2e"}
    manual_expected = {item.ac_id for item in items if item.verify == "manual"}

    runner = "manual"
    command = "-"
    executed_at = "N/A (仅人工验收)"
    e2e_results: Dict[str, dict] = {}
    manual_results: Dict[str, dict] = {}

    e2e_json_path = task_dir / "evidence" / "e2e-results.json"
    if e2e_expected:
        if not e2e_json_path.is_file():
            errors.append("缺少 evidence/e2e-results.json")
        else:
            data, err = _load_json_dict(e2e_json_path, "evidence/e2e-results.json")
            if err:
                errors.append(err)
            elif data is not None:
                runner = str(data.get("runner", "")).strip()
                command = str(data.get("command", "")).strip()
                executed_at = str(data.get("executed_at", "")).strip()
                if not runner:
                    errors.append("evidence/e2e-results.json 缺少非空字段 runner")
                    runner = "MISSING"
                if not command:
                    errors.append("evidence/e2e-results.json 缺少非空字段 command")
                    command = "MISSING"
                if not executed_at:
                    errors.append("evidence/e2e-results.json 缺少非空字段 executed_at")
                    executed_at = "MISSING"

                raw_results = data.get("results")
                if not isinstance(raw_results, list):
                    errors.append("evidence/e2e-results.json 字段 results 必须是数组")
                else:
                    for idx, entry in enumerate(raw_results, start=1):
                        if not isinstance(entry, dict):
                            errors.append(f"e2e-results.json 第 {idx} 项必须是对象")
                            continue
                        ac_id = str(entry.get("ac_id", "")).strip()
                        if ac_id not in ac_map:
                            errors.append(f"e2e-results.json 包含未在 04-acceptance.md 登记的 AC-ID: '{ac_id}'")
                            continue
                        if ac_map[ac_id].verify != "e2e":
                            errors.append(f"e2e-results.json 不应包含 manual 条目: {ac_id}")
                            continue
                        if ac_id in e2e_results:
                            errors.append(f"e2e-results.json 存在重复结果: {ac_id}")
                            continue
                        e2e_results[ac_id] = entry
    elif e2e_json_path.is_file():
        errors.append("04-acceptance.md 无 e2e 条目，但存在多余的 evidence/e2e-results.json")

    manual_json_path = task_dir / "evidence" / "manual-signoff.json"
    if manual_expected:
        if not manual_json_path.is_file():
            errors.append("存在 manual 验收项，但缺少 evidence/manual-signoff.json")
        else:
            data, err = _load_json_dict(manual_json_path, "evidence/manual-signoff.json")
            if err:
                errors.append(err)
            elif data is not None:
                raw_results = data.get("results")
                if not isinstance(raw_results, list):
                    errors.append("evidence/manual-signoff.json 字段 results 必须是数组")
                else:
                    for idx, entry in enumerate(raw_results, start=1):
                        if not isinstance(entry, dict):
                            errors.append(f"manual-signoff.json 第 {idx} 项必须是对象")
                            continue
                        ac_id = str(entry.get("ac_id", "")).strip()
                        if ac_id not in ac_map:
                            errors.append(f"manual-signoff.json 包含未在 04-acceptance.md 登记的 AC-ID: '{ac_id}'")
                            continue
                        if ac_map[ac_id].verify != "manual":
                            errors.append(f"manual-signoff.json 不应包含 e2e 条目: {ac_id}")
                            continue
                        if ac_id in manual_results:
                            errors.append(f"manual-signoff.json 存在重复结果: {ac_id}")
                            continue
                        manual_results[ac_id] = entry
    elif manual_json_path.is_file():
        errors.append("04-acceptance.md 无 manual 条目，但存在多余的 evidence/manual-signoff.json")

    alignment_rows: List[str] = []
    evidence_rows: List[str] = []
    passed = 0
    failed = 0
    missing = 0

    for item in items:
        reqs = ", ".join(item.req_ids)
        if item.verify == "e2e":
            entry = e2e_results.get(item.ac_id)
            if entry is None:
                errors.append(f"{item.ac_id}: 缺少 E2E 执行结果")
                missing += 1
                alignment_rows.append(
                    f"| {item.ac_id} | {reqs} | {_md_escape(item.description)} | e2e | MISSING | - | 缺少 E2E 执行结果 |"
                )
                continue

            status = str(entry.get("status", "")).strip().upper()
            if status not in VALID_STATUSES:
                errors.append(f"{item.ac_id}: 非法状态 '{entry.get('status')}'（仅允许 PASS/FAIL）")
                status = "INVALID"
                missing += 1
            elif status == "PASS":
                passed += 1
            else:
                failed += 1

            log_rel = str(entry.get("log", "")).strip()
            log_path, path_err = resolve_safe_evidence(task_dir, log_rel, item.ac_id)
            if path_err:
                errors.append(path_err)
                evidence_cell = f"`{_md_escape(log_rel or '-')}` (无效)"
            else:
                assert log_path is not None
                digest = sha256_file(log_path)
                size_bytes = log_path.stat().st_size
                norm_rel = Path(log_rel).as_posix()
                evidence_cell = f"`{norm_rel}`"
                evidence_rows.append(f"| {item.ac_id} | `{norm_rel}` | {size_bytes} | `{digest}` |")

            summary = _md_escape(str(entry.get("summary", "-")).strip() or "-")
            alignment_rows.append(
                f"| {item.ac_id} | {reqs} | {_md_escape(item.description)} | e2e | {status} | {evidence_cell} | {summary} |"
            )
        else:
            entry = manual_results.get(item.ac_id)
            if entry is None:
                errors.append(f"{item.ac_id}: 缺少人工验收签收记录")
                missing += 1
                alignment_rows.append(
                    f"| {item.ac_id} | {reqs} | {_md_escape(item.description)} | manual | MISSING | - | 缺少人工验收签收记录 |"
                )
                continue

            status = str(entry.get("status", "")).strip().upper()
            if status not in VALID_STATUSES:
                errors.append(f"{item.ac_id}: 非法状态 '{entry.get('status')}'（仅允许 PASS/FAIL）")
                status = "INVALID"
                missing += 1
            elif status == "PASS":
                passed += 1
            else:
                failed += 1

            verified_by = str(entry.get("verified_by", "")).strip()
            verified_at = str(entry.get("verified_at", "")).strip()
            if is_placeholder(verified_by):
                errors.append(f"{item.ac_id}: manual 签收缺少有效 verified_by")
            if not DATE_RE.match(verified_at):
                errors.append(f"{item.ac_id}: manual 签收 verified_at 须为 YYYY-MM-DD，收到 '{verified_at}'")

            ev_rel = str(entry.get("evidence", "")).strip()
            ev_path, path_err = resolve_safe_evidence(task_dir, ev_rel, item.ac_id)
            if path_err:
                errors.append(path_err)
                evidence_cell = f"`{_md_escape(ev_rel or '-')}` (无效)"
            else:
                assert ev_path is not None
                digest = sha256_file(ev_path)
                size_bytes = ev_path.stat().st_size
                norm_rel = Path(ev_rel).as_posix()
                evidence_cell = f"`{norm_rel}`"
                evidence_rows.append(f"| {item.ac_id} | `{norm_rel}` | {size_bytes} | `{digest}` |")

            summary_text = str(entry.get("summary", "")).strip()
            detail = f"签收: {verified_by} ({verified_at})"
            if summary_text:
                detail = f"{detail}; {summary_text}"
            alignment_rows.append(
                f"| {item.ac_id} | {reqs} | {_md_escape(item.description)} | manual | {status} | {evidence_cell} | {_md_escape(detail)} |"
            )

    total = len(items)
    all_pass = not errors and failed == 0 and missing == 0 and passed == total
    overall = "PASS" if all_pass else "FAIL"
    acceptance_digest = sha256_file(acceptance_path)

    report_lines = [
        f"# 05 E2E 验收报告（{task_dir.name}）",
        "",
        "> 本文件由 `scripts/generate-e2e-report.py` 根据 `04-acceptance.md` 与 `evidence/` 自动生成，**严禁手工编辑**。",
        "",
        "## 执行摘要",
        "",
        f"- Overall: **{overall}**",
        f"- Total: {total} | Passed: {passed} | Failed: {failed} | Missing: {missing}",
        f"- Runner: `{_md_escape(runner)}`",
        f"- Command: `{_md_escape(command)}`",
        f"- Executed-At: `{_md_escape(executed_at)}`",
        f"- Acceptance-SHA256: `{acceptance_digest}`",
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
