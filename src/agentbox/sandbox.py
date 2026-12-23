import math
import os
import subprocess
import uuid
from pathlib import Path


class SandboxError(Exception):
    pass


class DockerSandbox:
    def __init__(
        self,
        workspace,
        image="agentbox-sandbox:latest",
        max_output_bytes=256 * 1024
    ):
        self.workspace = Path(workspace).resolve()
        self.image = image
        self.max_output_bytes = max_output_bytes
        self.container_name = f"agentbox-{uuid.uuid4().hex[:12]}"
        self.running = False

        if not self.workspace.is_dir():
            raise SandboxError("Workspace directory does not exist.")

    def _truncate(self, text: str) -> str:
        encoded = text.encode("utf-8", errors="replace")
        if len(encoded) <= self.max_output_bytes:
            return text
        truncated = encoded[:self.max_output_bytes].decode("utf-8", errors="ignore")
        return truncated + "\n[output truncated]"

    def start(self):
        if self.running:
            return

        command = [
            "docker", "run", "-d",
            "--name", self.container_name,
            "--network", "none",
            "--read-only",
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "--pids-limit", "64",
            "--memory", "256m",
            "--cpus", "1",
            "--user", f"{os.getuid()}:{os.getgid()}",
            "--workdir", "/workspace",
            "--tmpfs", "/tmp:rw,nosuid,nodev,size=64m",
            "--mount",
            f"type=bind,source={self.workspace},target=/workspace",
            self.image,
            "sh", "-c", "while :; do sleep 3600; done"
        ]

        result = subprocess.run(
            command,
            capture_output=True,
            text=True
        )

        if result.returncode != 0:
            raise SandboxError(result.stderr.strip())

        self.running = True

    def run_shell(self, command, timeout=10, stdin_data=None):
        if not self.running:
            raise SandboxError("Sandbox is not running.")

        effective_timeout = max(0.1, float(timeout))
        inner_timeout = max(1, math.ceil(effective_timeout))

        docker_cmd = ["docker", "exec"]
        if stdin_data is not None:
            docker_cmd.append("-i")
        docker_cmd.extend([
            self.container_name,
            "timeout", "-k", "1", str(inner_timeout),
            "sh", "-lc", command
        ])

        try:
            result = subprocess.run(
                docker_cmd,
                input=stdin_data,
                capture_output=True,
                text=True,
                timeout=effective_timeout + 1
            )
        except subprocess.TimeoutExpired:
            raise SandboxError("Command timed out.")

        if result.returncode in (124, 137) and not result.stdout and not result.stderr:
            raise SandboxError("Command timed out.")

        return {
            "returncode": result.returncode,
            "stdout": self._truncate(result.stdout),
            "stderr": self._truncate(result.stderr)
        }

    def run_exec(self, args, timeout=10, stdin_data=None):
        """Run an argv command directly inside the container without a shell."""
        if not self.running:
            raise SandboxError("Sandbox is not running.")

        effective_timeout = max(0.1, float(timeout))
        inner_timeout = max(1, math.ceil(effective_timeout))

        docker_cmd = ["docker", "exec"]
        if stdin_data is not None:
            docker_cmd.append("-i")
        docker_cmd.extend([
            self.container_name,
            "timeout", "-k", "1", str(inner_timeout),
            *args
        ])

        try:
            result = subprocess.run(
                docker_cmd,
                input=stdin_data,
                capture_output=True,
                text=True,
                timeout=effective_timeout + 1
            )
        except subprocess.TimeoutExpired:
            raise SandboxError("Command timed out.")

        return {
            "returncode": result.returncode,
            "stdout": self._truncate(result.stdout),
            "stderr": self._truncate(result.stderr)
        }

    def stop(self):
        if not self.running:
            return

        subprocess.run(
            ["docker", "rm", "-f", self.container_name],
            capture_output=True,
            text=True
        )

        self.running = False