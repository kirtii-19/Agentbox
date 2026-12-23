
import yaml
import shlex
from enum import Enum
from pathlib import Path


class Decision(Enum):
    ALLOWED = "allowed"
    BLOCKED = "blocked"
    NEEDS_APPROVAL = "needs_approval"


class PolicyEngine:

    def __init__(self, policy_path: str):
        with open(policy_path, "r", encoding="utf-8") as f:
            self.policy = yaml.safe_load(f) or {}

        self.tools = self.policy.get("tools", {})
        self.budget = self.policy.get("budget", {})

    def evaluate(self, tool_name: str, args: dict):

        # 1. Check whether the tool is permitted
        allowed_tools = self.tools.get("allowed", [])

        if tool_name not in allowed_tools:
            return Decision.BLOCKED, "Tool is not allowed."

        
        # 2. Check shell command restrictions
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

            allowed_commands = self.tools.get(
                "shell", {}
            ).get("allowed_commands", [])

            if parsed[0] not in allowed_commands:
                return Decision.BLOCKED, (
                    f"Command '{parsed[0]}' is not allowed."
                )


        # 3. Check human approval requirement
        approval_tools = self.tools.get(
            "require_approval", []
        )

        if tool_name in approval_tools:
            return Decision.NEEDS_APPROVAL, (
                "Human approval is required."
            )

        return Decision.ALLOWED, "Tool call permitted."

    def get_budget(self):
        return {
            "max_tool_calls": self.budget.get(
                "max_tool_calls", 20
            ),
            "max_seconds": self.budget.get(
                "max_seconds", 120
            )
        }
