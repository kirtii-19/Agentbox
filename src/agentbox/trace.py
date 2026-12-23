import json
import time
from pathlib import Path


class TraceLogger:
    def __init__(self, agent_id=None):
        self.agent_id = agent_id
        self.status = "stopped"
        self.steps = []

    def set_status(self, status):
        self.status = status

    def log(self, step_type, agent_id=None, **fields):
        """Append a structured trace step matching the AgentBox trace schema."""
        entry = {
            "step": len(self.steps) + 1,
            "type": step_type,
            "timestamp": time.time(),
            "agent_id": agent_id if agent_id is not None else self.agent_id,
        }
        entry.update(fields)
        self.steps.append(entry)
        return entry

    def to_dict(self):
        return {
            "status": self.status,
            "agent_id": self.agent_id,
            "steps": self.steps,
        }

    def save(self, output_path):
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)

        with path.open("w", encoding="utf-8") as file:
            json.dump(self.to_dict(), file, indent=2)

    def get_steps(self):
        return self.steps

    def get_events(self):
        return self.steps