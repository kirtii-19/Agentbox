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
        execution_config = self.policy.get_execution_config()
        filesystem_config = self.policy.get_filesystem_config()

        self.command_timeout = execution_config["timeout_seconds"]
        self.max_output_bytes = execution_config["max_output_size_kb"] * 1024

        self.budget = BudgetManager(
            max_tool_calls=budget_config["max_tool_calls"],
            max_seconds=budget_config["max_seconds"]
        )

        self.trace = TraceLogger(agent_id=self.agent_id)

        # Create the agent workspace before initializing Docker.
        self.workspace.mkdir(parents=True, exist_ok=True)

        self.sandbox = DockerSandbox(
            self.workspace,
            max_output_bytes=self.max_output_bytes
        )

        self.tools = WorkspaceTools(
            self.sandbox,
            self.workspace,
            follow_symlinks=filesystem_config["follow_symlinks"],
            max_file_size_mb=filesystem_config["max_file_size_mb"],
            default_timeout=self.command_timeout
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

            if "\x00" in filename:
                raise ValueError(f"Invalid workspace path: {filename}")

            requested = Path(filename)

            if requested.is_absolute() or ".." in requested.parts:
                raise ValueError(f"Invalid workspace path: {filename}")

            destination = (self.workspace / requested).resolve()

            if not destination.is_relative_to(self.workspace):
                raise ValueError(f"Workspace escape detected: {filename}")

            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(content, encoding="utf-8")

    def execute_tool_call(self, tool_call):
        if not isinstance(tool_call, dict):
            self.budget.consume_tool_call()
            self.trace.log(
                "tool_call",
                self.agent_id,
                tool=None,
                args={}
            )
            self.trace.log(
                "policy_decision",
                self.agent_id,
                tool=None,
                decision=Decision.BLOCKED.value,
                reason="Invalid tool call format."
            )
            raise ToolError("Invalid tool call format.")

        name = tool_call.get("name")
        args = tool_call.get("args", {})

        self.trace.log(
            "tool_call",
            self.agent_id,
            tool=name,
            args=args
        )

        # Every attempted tool call consumes budget,
        # including calls that are blocked by policy.
        self.budget.consume_tool_call()

        decision, reason = self.policy.evaluate(name, args)

        self.trace.log(
            "policy_decision",
            self.agent_id,
            tool=name,
            decision=decision.value,
            reason=reason
        )

        if decision == Decision.BLOCKED:
            raise ToolError(f"Blocked by policy: {reason}")

        if decision == Decision.NEEDS_APPROVAL:
            self.trace.log(
                "approval_required",
                self.agent_id,
                tool=name,
                reason=reason
            )
            raise ToolError("Tool call requires human approval.")

        if name not in self.tool_map:
            raise ToolError(f"Unknown tool: {name}")

        if not isinstance(args, dict):
            raise ToolError("Tool arguments must be an object.")

        remaining = self.budget.remaining_time()
        if remaining <= 0:
            raise BudgetExceeded("Time budget exceeded.")

        effective_timeout = max(0.1, min(self.command_timeout, remaining))

        if name == "shell":
            if set(args.keys()) != {"command"}:
                raise ToolError("shell requires exactly 'command'.")
            result = self.tools.shell(
                command=args["command"],
                timeout=effective_timeout
            )
        elif name == "read_file":
            if set(args.keys()) != {"path"}:
                raise ToolError("read_file requires exactly 'path'.")
            result = self.tools.read_file(
                path=args["path"],
                timeout=effective_timeout
            )
        else:
            if set(args.keys()) != {"path", "content"}:
                raise ToolError("write_file requires exactly 'path' and 'content'.")
            result = self.tools.write_file(
                path=args["path"],
                content=args["content"],
                timeout=effective_timeout
            )

        self.budget.check_time()

        self.trace.log(
            "tool_result",
            self.agent_id,
            tool=name,
            status="success",
            result=result
        )

        return result

    def run(self):
        status = "error"

        try:
            task = self.load_task()
            self.prepare_workspace(task)

            self.trace.log(
                "agent_started",
                self.agent_id,
                task=task.get("task", "")
            )

            self.sandbox.start()

            script = task.get("script", [])

            for step_number, step in enumerate(script, start=1):
                self.budget.check_time()

                if not isinstance(step, dict):
                    self.trace.log(
                        "llm",
                        self.agent_id,
                        output="",
                        error=f"Invalid script step at index {step_number}"
                    )
                    continue

                if "tool_call" in step:
                    tool_name = (
                        step["tool_call"].get("name")
                        if isinstance(step["tool_call"], dict)
                        else None
                    )
                    try:
                        result = self.execute_tool_call(step["tool_call"])
                        print(f"Tool result: {result}")

                    except BudgetExceeded:
                        raise

                    except Exception as e:
                        error_text = str(e)
                        self.trace.log(
                            "tool_result",
                            self.agent_id,
                            tool=tool_name,
                            status="error",
                            result=error_text,
                            error=error_text
                        )
                        print(f"Tool error: {error_text}")

                elif "text" in step:
                    self.trace.log(
                        "llm",
                        self.agent_id,
                        output=step["text"]
                    )
                    print(step["text"])

                else:
                    self.trace.log(
                        "llm",
                        self.agent_id,
                        output="",
                        error=f"Invalid script step at index {step_number}"
                    )

            self.budget.check_time()
            status = "completed"

            self.trace.log(
                "agent_completed",
                self.agent_id,
                status=status
            )

        except BudgetExceeded as e:
            status = "budget_exceeded"

            self.trace.log(
                "budget_exceeded",
                self.agent_id,
                reason=str(e)
            )

        except Exception as e:
            status = "error"

            self.trace.log(
                "agent_error",
                self.agent_id,
                error=str(e)
            )

        finally:
            self.trace.set_status(status)
            self.sandbox.stop()
            self.trace.save(self.trace_path)

        return {
            "agent_id": self.agent_id,
            "status": status,
            "tool_calls": self.budget.tool_calls,
            "trace": str(self.trace_path)
        }
