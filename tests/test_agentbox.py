import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agentbox.budget import BudgetExceeded, BudgetManager
from agentbox.policy import Decision, PolicyEngine
from agentbox.tools import ToolError, WorkspaceTools
from agentbox.trace import TraceLogger


class FakeSandbox:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        self.last_shell = None
        self.last_exec = None

    def run_shell(self, command, timeout=10, stdin_data=None):
        self.last_shell = (command, timeout, stdin_data)
        return {
            "returncode": self.returncode,
            "stdout": self.stdout,
            "stderr": self.stderr,
        }

    def run_exec(self, args, timeout=10, stdin_data=None):
        self.last_exec = (args, timeout, stdin_data)
        return {
            "returncode": self.returncode,
            "stdout": self.stdout,
            "stderr": self.stderr,
        }


class AgentBoxUnitTests(unittest.TestCase):
    def _write_policy(self, tmpdir, text):
        path = Path(tmpdir) / "policy.yaml"
        path.write_text(text, encoding="utf-8")
        return str(path)

    def test_policy_handles_null_sections_and_invalid_args(self):
        with tempfile.TemporaryDirectory() as tmp:
            policy_path = self._write_policy(
                tmp,
                """
tools:
  allowed:
  shell:
    allowed_commands:
  require_approval:
budget:
  max_tool_calls:
  max_seconds:
filesystem:
execution:
""",
            )
            engine = PolicyEngine(policy_path)
            decision, _ = engine.evaluate("read_file", {"path": "a.txt"})
            self.assertEqual(decision, Decision.BLOCKED)

            decision, _ = engine.evaluate("shell", "not-a-dict")
            self.assertEqual(decision, Decision.BLOCKED)

            self.assertEqual(engine.get_budget()["max_tool_calls"], 20)
            self.assertEqual(engine.get_execution_config()["timeout_seconds"], 10)
            self.assertFalse(engine.get_filesystem_config()["follow_symlinks"])

    def test_policy_blocks_operators_and_requires_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            policy_path = self._write_policy(
                tmp,
                """
tools:
  allowed: [read_file, shell]
  shell:
    allowed_commands: [ls]
  require_approval: [shell]
budget:
  max_tool_calls: 5
  max_seconds: 10
""",
            )
            engine = PolicyEngine(policy_path)
            self.assertEqual(
                engine.evaluate("shell", {"command": "ls; whoami"})[0],
                Decision.BLOCKED,
            )
            self.assertEqual(
                engine.evaluate("shell", {"command": "cat /etc/passwd"})[0],
                Decision.BLOCKED,
            )
            self.assertEqual(
                engine.evaluate("shell", {"command": "ls"})[0],
                Decision.NEEDS_APPROVAL,
            )

    def test_trace_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace_path = Path(tmp) / "trace.json"
            trace = TraceLogger(agent_id="a1")
            trace.log("llm", output="hello")
            trace.log("tool_call", tool="read_file", args={"path": "notes.txt"})
            trace.log("policy_decision", decision="allowed", reason="ok")
            trace.log("tool_result", result="data")
            trace.set_status("completed")
            trace.save(trace_path)

            payload = json.loads(trace_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["status"], "completed")
            self.assertEqual(len(payload["steps"]), 4)
            self.assertEqual([s["step"] for s in payload["steps"]], [1, 2, 3, 4])
            self.assertEqual(payload["steps"][0]["type"], "llm")
            self.assertEqual(payload["steps"][0]["output"], "hello")
            self.assertEqual(payload["steps"][2]["decision"], "allowed")

    def test_tools_path_validation_and_combined_shell_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            sandbox = FakeSandbox(returncode=0, stdout="out\n", stderr="err\n")
            tools = WorkspaceTools(sandbox, tmp, max_file_size_mb=1)

            with self.assertRaises(ToolError):
                tools._validate_path("/etc/passwd")
            with self.assertRaises(ToolError):
                tools._validate_path("../secret.txt")
            with self.assertRaises(ToolError):
                tools._validate_path("a\x00b")

            self.assertEqual(tools.shell("echo hi"), "out\nerr\n")

            fail_sandbox = FakeSandbox(returncode=2, stdout="partial\n", stderr="boom\n")
            fail_tools = WorkspaceTools(fail_sandbox, tmp)
            with self.assertRaises(ToolError) as ctx:
                fail_tools.shell("false")
            self.assertIn("partial", str(ctx.exception))
            self.assertIn("boom", str(ctx.exception))

            with self.assertRaises(ToolError):
                tools.write_file("big.txt", "x" * (2 * 1024 * 1024))

    def test_budget_manager_counts_calls(self):
        budget = BudgetManager(max_tool_calls=2, max_seconds=10)
        budget.consume_tool_call()
        budget.consume_tool_call()
        with self.assertRaises(BudgetExceeded):
            budget.consume_tool_call()


if __name__ == "__main__":
    unittest.main()
