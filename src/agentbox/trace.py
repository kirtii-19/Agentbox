import json
import time
from pathlib import Path


class TraceLogger:
    def __init__(self):
        self.events = []

    def log(self, event_type, agent_id, details=None):
        event = {
            "timestamp": time.time(),
            "event": event_type,
            "agent_id": agent_id,
            "details": details or {}
        }

        self.events.append(event)

    def save(self, output_path):
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)

        with path.open("w", encoding="utf-8") as file:
            json.dump(self.events, file, indent=2)

    def get_events(self):
        return self.events