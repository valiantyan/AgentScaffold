#!/usr/bin/env python3
"""AgentScaffold 任务门禁、报告防伪与 PR Gate 单元测试。"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = REPO_ROOT / "scripts"
VERIFY_SCRIPT = SCRIPTS_DIR / "verify-tasks.py"
GENERATE_SCRIPT = SCRIPTS_DIR / "generate-e2e-report.py"
NEW_TASK_SCRIPT = SCRIPTS_DIR / "new-task.sh"


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _run_py(script: Path, *args: str, cwd: Path = REPO_ROOT) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
    )


def _create_valid_task(task_dir: Path, include_manual: bool = False) -> None:
    _write(
        task_dir / "01-clarification.md",
        "\n".join(
            [
                f"- Task-ID: {task_dir.name}",
                "- Status: Confirmed",
                "- Confirmed-By: @alice",
                "- Confirmed-At: 2026-12-29",
                "",
                "# 01 需求澄清",
                "",
                "## 目标定义",
                "- 支持用户登录。",
                "",
            ]
        ),
    )

    ac_rows = [
        "| AC-01 | REQ-01 | 正确凭证登录成功 | e2e | - |",
    ]
    req_rows = [
        "| REQ-01 | 用户名密码登录 | P0 |",
    ]
    task_rows = [
        "| TASK-01 | REQ-01 | 实现登录接口 | src/auth.py |",
    ]
    if include_manual:
        req_rows.append("| REQ-02 | 视觉间距符合设计稿 | P1 |")
        task_rows.append("| TASK-02 | REQ-02 | 调整登录卡片样式 | src/ui.css |")
        ac_rows.append("| AC-02 | REQ-02 | 真机大屏视觉对齐 | manual | 需真机人工核验字体渲染 |")

    _write(
        task_dir / "02-requirements.md",
        "\n".join(
            [
                f"- Task-ID: {task_dir.name}",
                "- Status: Approved",
                "- Approved-By: @alice",
                "- Approved-At: 2026-12-29",
                "",
                "# 02 需求文档",
                "",
                "## 需求清单",
                "",
                "| REQ-ID | 需求描述 | 优先级 |",
                "| --- | --- | --- |",
                *req_rows,
                "",
                "## 验收标准",
                "",
                "| AC-ID | 关联 REQ | 验收标准描述 | 验证方式 | 人工豁免理由 |",
                "| --- | --- | --- | --- | --- |",
                *ac_rows,
                "",
            ]
        ),
    )

    _write(
        task_dir / "03-execution-plan.md",
        "\n".join(
            [
                f"- Task-ID: {task_dir.name}",
                "- Status: Draft",
                "",
                "# 03 执行计划",
                "",
                "## 执行步骤",
                "",
                "| TASK-ID | 关联 REQ | 执行内容 | 涉及文件 |",
                "| --- | --- | --- | --- |",
                *task_rows,
                "",
            ]
        ),
    )

    _write(
        task_dir / "04-acceptance.md",
        "\n".join(
            [
                f"- Task-ID: {task_dir.name}",
                "- Status: Frozen",
                "",
                "# 04 验收文档",
                "",
                "## 验收清单",
                "",
                "| AC-ID | 关联 REQ | 验收标准描述 | 验证方式 | 人工豁免理由 |",
                "| --- | --- | --- | --- | --- |",
                *ac_rows,
                "",
            ]
        ),
    )

    _write(task_dir / "evidence" / "AC-01.log", "PASS: login returned 200 OK\n")
    _write(
        task_dir / "evidence" / "e2e-results.json",
        json.dumps(
            {
                "runner": "shell",
                "command": "./scripts/e2e-project.sh " + str(task_dir),
                "executed_at": "2026-12-29T12:00:00Z",
                "results": [
                    {
                        "ac_id": "AC-01",
                        "status": "PASS",
                        "log": "evidence/AC-01.log",
                        "summary": "登录成功",
                    }
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
    )

    if include_manual:
        _write(task_dir / "evidence" / "AC-02-manual.md", "已核验真机截图，字体与间距一致。\n")
        _write(
            task_dir / "evidence" / "manual-signoff.json",
            json.dumps(
                {
                    "results": [
                        {
                            "ac_id": "AC-02",
                            "status": "PASS",
                            "verified_by": "@bob",
                            "verified_at": "2026-12-29",
                            "evidence": "evidence/AC-02-manual.md",
                            "summary": "视觉确认通过",
                        }
                    ]
                },
                ensure_ascii=False,
                indent=2,
            ),
        )

    proc = _run_py(GENERATE_SCRIPT, str(task_dir))
    assert proc.returncode == 0, f"报告生成失败: {proc.stdout}\n{proc.stderr}"


class TaskGatesTest(unittest.TestCase):
    def test_happy_path_e2e_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            task_dir = Path(tmp) / "docs" / "tasks" / "0001-user-login"
            _create_valid_task(task_dir, include_manual=False)
            res = _run_py(VERIFY_SCRIPT, "--task", str(task_dir))
            self.assertEqual(res.returncode, 0, res.stderr)

    def test_happy_path_with_approved_manual(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            task_dir = Path(tmp) / "docs" / "tasks" / "0002-login-ui"
            _create_valid_task(task_dir, include_manual=True)
            res = _run_py(VERIFY_SCRIPT, "--task", str(task_dir))
            self.assertEqual(res.returncode, 0, res.stderr)

    def test_fails_when_clarification_or_requirements_draft(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            task_dir = Path(tmp) / "0001-draft"
            _create_valid_task(task_dir)
            p1 = task_dir / "01-clarification.md"
            p1.write_text(p1.read_text(encoding="utf-8").replace("Confirmed", "Draft"), encoding="utf-8")
            p2 = task_dir / "02-requirements.md"
            p2.write_text(p2.read_text(encoding="utf-8").replace("Approved", "Draft"), encoding="utf-8")
            res = _run_py(VERIFY_SCRIPT, "--task", str(task_dir))
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("01-clarification.md", res.stderr)
            self.assertIn("02-requirements.md", res.stderr)

    def test_fails_when_req_missing_in_execution_plan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            task_dir = Path(tmp) / "0001-missing-task"
            _create_valid_task(task_dir, include_manual=True)
            p3 = task_dir / "03-execution-plan.md"
            lines = [ln for ln in p3.read_text(encoding="utf-8").splitlines() if "TASK-02" not in ln]
            p3.write_text("\n".join(lines) + "\n", encoding="utf-8")
            res = _run_py(VERIFY_SCRIPT, "--task", str(task_dir))
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("REQ-02", res.stderr)

    def test_fails_when_acceptance_diverges_from_requirements(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            task_dir = Path(tmp) / "0001-drift"
            _create_valid_task(task_dir)
            p4 = task_dir / "04-acceptance.md"
            p4.write_text(
                p4.read_text(encoding="utf-8").replace("正确凭证登录成功", "随便改写的描述"),
                encoding="utf-8",
            )
            res = _run_py(VERIFY_SCRIPT, "--task", str(task_dir))
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("不一致", res.stderr)

    def test_fails_when_manual_reason_is_placeholder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            task_dir = Path(tmp) / "0001-bad-manual"
            _create_valid_task(task_dir, include_manual=True)
            for name in ("02-requirements.md", "04-acceptance.md"):
                p = task_dir / name
                p.write_text(
                    p.read_text(encoding="utf-8").replace("需真机人工核验字体渲染", "-"),
                    encoding="utf-8",
                )
            res = _run_py(VERIFY_SCRIPT, "--task", str(task_dir))
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("manual", res.stderr)

    def test_fails_when_report_hand_edited(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            task_dir = Path(tmp) / "0001-tampered"
            _create_valid_task(task_dir)
            report = task_dir / "05-e2e-report.md"
            report.write_text(report.read_text(encoding="utf-8") + "\n手动追加\n", encoding="utf-8")
            res = _run_py(VERIFY_SCRIPT, "--task", str(task_dir))
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("05-e2e-report.md", res.stderr)

    def test_fails_on_path_traversal_and_empty_log(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            outside = Path(tmp) / "secret.log"
            outside.write_text("not allowed\n", encoding="utf-8")
            task_dir = Path(tmp) / "0001-traversal"
            _create_valid_task(task_dir)

            results_path = task_dir / "evidence" / "e2e-results.json"
            data = json.loads(results_path.read_text(encoding="utf-8"))
            data["results"][0]["log"] = "../secret.log"
            results_path.write_text(json.dumps(data), encoding="utf-8")

            res = _run_py(GENERATE_SCRIPT, str(task_dir))
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("上级目录", res.stderr)

            data["results"][0]["log"] = "evidence/AC-01.log"
            results_path.write_text(json.dumps(data), encoding="utf-8")
            (task_dir / "evidence" / "AC-01.log").write_text("", encoding="utf-8")
            res_empty = _run_py(GENERATE_SCRIPT, str(task_dir))
            self.assertNotEqual(res_empty.returncode, 0)
            self.assertIn("为空", res_empty.stderr)

    def test_fails_when_ac_status_is_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            task_dir = Path(tmp) / "0001-fail"
            _create_valid_task(task_dir)
            results_path = task_dir / "evidence" / "e2e-results.json"
            data = json.loads(results_path.read_text(encoding="utf-8"))
            data["results"][0]["status"] = "FAIL"
            results_path.write_text(json.dumps(data), encoding="utf-8")

            gen = _run_py(GENERATE_SCRIPT, str(task_dir))
            self.assertNotEqual(gen.returncode, 0)
            verify = _run_py(VERIFY_SCRIPT, "--task", str(task_dir))
            self.assertNotEqual(verify.returncode, 0)
            self.assertIn("FAIL", verify.stderr)

    def test_pr_gate_modes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            self._git(repo, "init", "-b", "main")
            self._git(repo, "config", "user.email", "test@example.com")
            self._git(repo, "config", "user.name", "Tester")

            _write(repo / "README.md", "# init\n")
            _write(repo / "src" / "app.py", "x = 1\n")
            self._git(repo, "add", ".")
            self._git(repo, "commit", "-m", "chore: init")

            # 1) 纯文档 PR 放行
            self._git(repo, "checkout", "-b", "docs-only")
            _write(repo / "README.md", "# updated\n")
            self._git(repo, "add", ".")
            self._git(repo, "commit", "-m", "docs: update readme")
            res = _run_py(
                VERIFY_SCRIPT, "--pr-gate", "--base", "main", "--head", "HEAD", "--repo-root", str(repo)
            )
            self.assertEqual(res.returncode, 0, res.stderr)

            # 2) 改代码不带任务目录应失败
            self._git(repo, "checkout", "-b", "code-no-task", "main")
            _write(repo / "src" / "app.py", "x = 2\n")
            self._git(repo, "add", ".")
            self._git(repo, "commit", "-m", "fix: bump x")
            res_fail = _run_py(
                VERIFY_SCRIPT, "--pr-gate", "--base", "main", "--head", "HEAD", "--repo-root", str(repo)
            )
            self.assertNotEqual(res_fail.returncode, 0)

            # 3) 带 skip-task-docs 标签放行
            res_label = _run_py(
                VERIFY_SCRIPT,
                "--pr-gate",
                "--base",
                "main",
                "--head",
                "HEAD",
                "--labels",
                "skip-task-docs",
                "--repo-root",
                str(repo),
            )
            self.assertEqual(res_label.returncode, 0, res_label.stderr)

            # 4) 带完整合法任务目录放行
            _create_valid_task(repo / "docs" / "tasks" / "0001-bump-x")
            self._git(repo, "add", ".")
            self._git(repo, "commit", "-m", "feat: add task docs")
            res_ok = _run_py(
                VERIFY_SCRIPT, "--pr-gate", "--base", "main", "--head", "HEAD", "--repo-root", str(repo)
            )
            self.assertEqual(res_ok.returncode, 0, res_ok.stderr)

    def test_new_task_script_creates_templates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_repo = Path(tmp) / "repo"
            shutil.copytree(REPO_ROOT / "docs" / "tasks" / ".templates", fake_repo / "docs" / "tasks" / ".templates")
            (fake_repo / "scripts").mkdir(parents=True)
            shutil.copy2(NEW_TASK_SCRIPT, fake_repo / "scripts" / "new-task.sh")

            proc = subprocess.run(
                ["bash", str(fake_repo / "scripts" / "new-task.sh"), "0007", "demo-task"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            created = fake_repo / "docs" / "tasks" / "0007-demo-task"
            self.assertTrue((created / "evidence").is_dir())
            for name in ("01-clarification.md", "02-requirements.md", "03-execution-plan.md", "04-acceptance.md"):
                content = (created / name).read_text(encoding="utf-8")
                self.assertIn("0007-demo-task", content)
                self.assertNotIn("{{TASK_ID}}", content)

    def test_e2e_sh_updates_report_even_when_runner_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_repo = Path(tmp) / "repo"
            (fake_repo / "scripts").mkdir(parents=True)
            for name in ("e2e.sh", "generate-e2e-report.py", "task_contract.py"):
                shutil.copy2(SCRIPTS_DIR / name, fake_repo / "scripts" / name)
            task_dir = fake_repo / "docs" / "tasks" / "0001-e2e-runner"
            _create_valid_task(task_dir)

            runner = fake_repo / "scripts" / "e2e-project.sh"
            _write(
                runner,
                """#!/usr/bin/env bash
set -euo pipefail
TASK_DIR="$1"
MODE="${MOCK_E2E_MODE:-pass}"
echo "mock run: $MODE" > "$TASK_DIR/evidence/AC-01.log"
STATUS="PASS"
RC=0
if [ "$MODE" = "fail" ]; then
  STATUS="FAIL"
  RC=1
fi
cat > "$TASK_DIR/evidence/e2e-results.json" <<JSON
{
  "runner": "mock",
  "command": "./scripts/e2e-project.sh $TASK_DIR",
  "executed_at": "2026-12-29T12:00:00Z",
  "results": [
    {"ac_id": "AC-01", "status": "$STATUS", "log": "evidence/AC-01.log", "summary": "$MODE"}
  ]
}
JSON
exit "$RC"
""",
            )
            runner.chmod(0o755)

            pass_env = os.environ.copy()
            pass_env["MOCK_E2E_MODE"] = "pass"
            pass_proc = subprocess.run(
                ["bash", str(fake_repo / "scripts" / "e2e.sh"), str(task_dir)],
                capture_output=True,
                text=True,
                env=pass_env,
            )
            self.assertEqual(pass_proc.returncode, 0, pass_proc.stderr)
            self.assertIn("Overall: **PASS**", (task_dir / "05-e2e-report.md").read_text(encoding="utf-8"))

            fail_env = os.environ.copy()
            fail_env["MOCK_E2E_MODE"] = "fail"
            fail_proc = subprocess.run(
                ["bash", str(fake_repo / "scripts" / "e2e.sh"), str(task_dir)],
                capture_output=True,
                text=True,
                env=fail_env,
            )
            self.assertNotEqual(fail_proc.returncode, 0)
            self.assertIn("Overall: **FAIL**", (task_dir / "05-e2e-report.md").read_text(encoding="utf-8"))

    def test_rejects_evidence_outside_subdir_or_reserved_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            task_dir = Path(tmp) / "0001-bad-evidence"
            _create_valid_task(task_dir)
            results_path = task_dir / "evidence" / "e2e-results.json"

            for bad_path in ("04-acceptance.md", "evidence/e2e-results.json"):
                data = json.loads(results_path.read_text(encoding="utf-8"))
                data["results"][0]["log"] = bad_path
                results_path.write_text(json.dumps(data), encoding="utf-8")
                res = _run_py(GENERATE_SCRIPT, str(task_dir))
                self.assertNotEqual(res.returncode, 0, f"应拒绝路径: {bad_path}")

    def test_escaped_pipe_in_acceptance_description(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            task_dir = Path(tmp) / "0001-pipe"
            _create_valid_task(task_dir)
            for name in ("02-requirements.md", "04-acceptance.md"):
                p = task_dir / name
                p.write_text(
                    p.read_text(encoding="utf-8").replace("正确凭证登录成功", r"支持 A \| B 格式"),
                    encoding="utf-8",
                )
            gen = _run_py(GENERATE_SCRIPT, str(task_dir))
            self.assertEqual(gen.returncode, 0, gen.stderr)
            verify = _run_py(VERIFY_SCRIPT, "--task", str(task_dir))
            self.assertEqual(verify.returncode, 0, verify.stderr)

    def test_rejects_invalid_dir_name_task_id_and_calendar_date(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_dir = Path(tmp) / "login-fix"
            _create_valid_task(bad_dir)
            res_dir = _run_py(VERIFY_SCRIPT, "--task", str(bad_dir))
            self.assertNotEqual(res_dir.returncode, 0)
            self.assertIn("不符合 <id>-<slug> 规范", res_dir.stderr)

            good_dir = Path(tmp) / "0001-meta-check"
            _create_valid_task(good_dir)
            p1 = good_dir / "01-clarification.md"
            p1.write_text(
                p1.read_text(encoding="utf-8")
                .replace("- Task-ID: 0001-meta-check", "- Task-ID: 9999-wrong")
                .replace("2026-12-29", "2026-99-99"),
                encoding="utf-8",
            )
            res_meta = _run_py(VERIFY_SCRIPT, "--task", str(good_dir))
            self.assertNotEqual(res_meta.returncode, 0)
            self.assertIn("Task-ID", res_meta.stderr)
            self.assertIn("2026-99-99", res_meta.stderr)

    def test_generate_report_from_relative_dot_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            task_dir = Path(tmp) / "docs" / "tasks" / "0003-rel-dot"
            _create_valid_task(task_dir)
            gen = _run_py(GENERATE_SCRIPT, ".", cwd=task_dir)
            self.assertEqual(gen.returncode, 0, gen.stderr)
            report = (task_dir / "05-e2e-report.md").read_text(encoding="utf-8")
            self.assertIn("# 05 E2E 验收报告（0003-rel-dot）", report)
            verify = _run_py(VERIFY_SCRIPT, "--all", "--repo-root", tmp)
            self.assertEqual(verify.returncode, 0, verify.stderr)

    @staticmethod
    def _git(cwd: Path, *args: str) -> None:
        proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
        assert proc.returncode == 0, f"git {' '.join(args)} 失败: {proc.stderr}"


if __name__ == "__main__":
    unittest.main()
