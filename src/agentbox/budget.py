import time


class BudgetExceeded(Exception):
    pass


class BudgetManager:
    def __init__(self, max_tool_calls=20, max_seconds=120):
        self.max_tool_calls = max_tool_calls
        self.max_seconds = max_seconds

        self.tool_calls = 0
        self.start_time = time.monotonic()

    def check_time(self):
        elapsed = time.monotonic() - self.start_time

        if elapsed >= self.max_seconds:
            raise BudgetExceeded("Time budget exceeded.")

    def consume_tool_call(self):
        self.check_time()

        if self.tool_calls >= self.max_tool_calls:
            raise BudgetExceeded("Tool-call budget exceeded.")

        self.tool_calls += 1

    def remaining_time(self):
        elapsed = time.monotonic() - self.start_time
        return max(0, self.max_seconds - elapsed)