import shlex
from enum import Enum

import yaml


class Decision(Enum):
    ALLOWED = "allowed"
    BLOCKED = "blocked"
    NEEDS_APPROVAL = "needs_approval"


class PolicyEngine:

    def __init__(self, policy_path: str):
        with open(policy_path, "r", encoding="utf-8") as f:
            self.policy = yaml.safe_load(f) or {}

        if not isinstance(self.policy, dict):
            raise ValueError("Policy file must be a YAML mapping.")

        self.tools = self.policy.get("tools") or {}
        self.budget = self.policy.get("budget") or {}
        self.filesystem = self.policy.get("filesystem") or {}
        self.execution = self.policy.get("execution") or {}

    def evaluate(self, tool_name, args):
        if not isinstance(tool_name, str) or not tool_name:
            return Decision.BLOCKED, "Invalid tool name."

        if not isinstance(args, dict):
            return Decision.BLOCKED, "Tool arguments must be an object."

        # 1. Check whether the tool is permitted.
        allowed_tools = self.tools.get("allowed") or []

        if tool_name not in allowed_tools:
            return Decision.BLOCKED, f"Tool '{tool_name}' is not allowed."

        # 2. Check shell command restrictions.
        if tool_name == "shell":
            command = args.get("command", "")

            if not isinstance(command, str) or not command.strip():
                return Decision.BLOCKED, "Invalid or empty shell command."

            # Reject shell operators, substitutions and redirections.
            forbidden = [";", "|", "&", ">", "<", "`", "$",
                         "(", ")", "\n", "\r"]

            if any(char in command for char in forbidden):
                return Decision.BLOCKED, "Shell operators are not allowed."

            try:
                parsed = shlex.split(command)
            except ValueError:
                return Decision.BLOCKED, "Invalid shell command."

            if not parsed:
                return Decision.BLOCKED, "Empty shell command."

            shell_config = self.tools.get("shell") or {}
            allowed_commands = shell_config.get("allowed_commands") or []

            if parsed[0] not in allowed_commands:
                return Decision.BLOCKED, (
                    f"Command '{parsed[0]}' is not allowed."
                )

        # 3. Check human approval requirement.
        approval_tools = self.tools.get("require_approval") or []

        if tool_name in approval_tools:
            return Decision.NEEDS_APPROVAL, (
                "Human approval is required."
            )

        return Decision.ALLOWED, "Tool call permitted."

    def get_budget(self):
        max_tool_calls = self.budget.get("max_tool_calls", 20)
        max_seconds = self.budget.get("max_seconds", 120)

        return {
            "max_tool_calls": 20 if max_tool_calls is None else max_tool_calls,
            "max_seconds": 120 if max_seconds is None else max_seconds,
        }

    def get_filesystem_config(self):
        follow_symlinks = self.filesystem.get("follow_symlinks", False)
        max_file_size_mb = self.filesystem.get("max_file_size_mb", 5)

        return {
            "follow_symlinks": bool(follow_symlinks),
            "max_file_size_mb": 5 if max_file_size_mb is None else max_file_size_mb,
        }

    def get_execution_config(self):
        max_output_size_kb = self.execution.get("max_output_size_kb", 256)
        timeout_seconds = self.execution.get("timeout_seconds", 10)

        return {
            "max_output_size_kb": 256 if max_output_size_kb is None else max_output_size_kb,
            "timeout_seconds": 10 if timeout_seconds is None else timeout_seconds,
        }
