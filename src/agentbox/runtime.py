
import json
from pathlib import Path

from agentbox.policy import PolicyEngine, Decision
from agentbox.budget import BudgetManager, BudgetExceeded
from agentbox.trace import TraceLogger
from agentbox.sandbox import DockerSandbox
from agentbox.tools import WorkspaceTools, ToolError


class AgentRuntime:
    def __init__(
        self,
        task_path,
        policy_path,
        workspace,
        agent_id="agent-1",
        trace_path="trace.json"
    ):
        self.task_path = Path(task_path)
        self.policy_path = Path(policy_path)
        self.workspace = Path(workspace).resolve()
        self.agent_id = agent_id
        self.trace_path = trace_path

        self.policy = PolicyEngine(str(self.policy_path))

        budget_config = self.policy.get_budget()

        self.budget = BudgetManager(
            max_tool_calls=budget_config["max_tool_calls"],
            max_seconds=budget_config["max_seconds"]
        )

        self.trace = TraceLogger()

# Create the agent workspace before initializing Docker
        self.workspace.mkdir(parents=True, exist_ok=True)

        self.sandbox = DockerSandbox(self.workspace)

        self.tools = WorkspaceTools(
            self.sandbox,
            self.workspace
        )

        self.tool_map = {
            "read_file": self.tools.read_file,
            "write_file": self.tools.write_file,
            "shell": self.tools.shell
        }

    def load_task(self):
        with self.task_path.open("r", encoding="utf-8") as file:
            return json.load(file)

    def prepare_workspace(self, task):
        """Create the initial files supplied by the task."""

        self.workspace.mkdir(parents=True, exist_ok=True)

        workspace_files = task.get("workspace_files", {})

        if not isinstance(workspace_files, dict):
            raise ValueError("workspace_files must be a JSON object.")

        for filename, content in workspace_files.items():
            if not isinstance(filename, str) or not isinstance(content, str):
                raise ValueError("Invalid workspace file entry.")

            requested = Path(filename)

            if requested.is_absolute() or ".." in requested.parts:
                raise ValueError(f"Invalid workspace path: {filename}")

            destination = (self.workspace / requested).resolve()

            if not destination.is_relative_to(self.workspace):
                raise ValueError(f"Workspace escape detected: {filename}")

            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(content, encoding="utf-8")

    def execute_tool_call(self, tool_call):
        name = tool_call.get("name")
        args = tool_call.get("args", {})

        self.trace.log(
            "tool_call",
            self.agent_id,
            {"tool": name, "args": args}
        )

        # Every attempted tool call consumes budget,
        # including calls that are blocked by policy.
        self.budget.consume_tool_call()

        decision, reason = self.policy.evaluate(name, args)

        self.trace.log(
            "policy_decision",
            self.agent_id,
            {
                "tool": name,
                "decision": decision.value,
                "reason": reason
            }
        )

        if decision == Decision.BLOCKED:
            raise ToolError(reason)

        if decision == Decision.NEEDS_APPROVAL:
            self.trace.log(
                "approval_required",
                self.agent_id,
                {"tool": name, "reason": reason}
            )
            raise ToolError("Tool call requires human approval.")

        if name not in self.tool_map:
            raise ToolError("Unknown tool.")

        if not isinstance(args, dict):
            raise ToolError("Tool arguments must be an object.")

        result = self.tool_map[name](**args)

        self.trace.log(
            "tool_result",
            self.agent_id,
            {
                "tool": name,
                "status": "success",
                "result": result
            }
        )

        return result

    def run(self):
        status = "failed"
        task = None

        try:
            task = self.load_task()
            self.prepare_workspace(task)

            self.trace.log(
                "agent_started",
                self.agent_id,
                {"task": task.get("task", "")}
            )

            self.sandbox.start()

            script = task.get("script", [])

            for step_number, step in enumerate(script, start=1):
                self.budget.check_time()

                if "tool_call" in step:
                    try:
                        result = self.execute_tool_call(step["tool_call"])
                        print(f"Tool result: {result}")

                    except BudgetExceeded:
                        raise

                    except Exception as e:
                        self.trace.log(
                            "tool_result",
                            self.agent_id,
                            {
                                "status": "error",
                                "error": str(e)
                            }
                        )
                        print(f"Tool error: {e}")

                elif "text" in step:
                    self.trace.log(
                        "model_output",
                        self.agent_id,
                        {"text": step["text"]}
                    )
                    print(step["text"])

                else:
                    self.trace.log(
                        "model_output",
                        self.agent_id,
                        {
                            "error": "Invalid script step",
                            "step": step_number
                        }
                    )

            self.budget.check_time()
            status = "completed"

            self.trace.log(
                "agent_completed",
                self.agent_id,
                {"status": status}
            )

        except BudgetExceeded as e:
            status = "budget_exceeded"

            self.trace.log(
                "budget_exceeded",
                self.agent_id,
                {"reason": str(e)}
            )

        except Exception as e:
            status = "failed"

            self.trace.log(
                "agent_failed",
                self.agent_id,
                {"error": str(e)}
            )

        finally:
            self.sandbox.stop()
            self.trace.save(self.trace_path)

        return {
            "agent_id": self.agent_id,
            "status": status,
            "tool_calls": self.budget.tool_calls,
            "trace": str(self.trace_path)
        }
