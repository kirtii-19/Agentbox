import os
import subprocess
import uuid
from pathlib import Path


class SandboxError(Exception):
    pass


class DockerSandbox:
    def __init__(self, workspace, image="agentbox-sandbox:latest"):
        self.workspace = Path(workspace).resolve()
        self.image = image
        self.container_name = f"agentbox-{uuid.uuid4().hex[:12]}"
        self.running = False

        if not self.workspace.is_dir():
            raise SandboxError("Workspace directory does not exist.")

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

    def run_shell(self, command, timeout=10):
        if not self.running:
            raise SandboxError("Sandbox is not running.")

        try:
            result = subprocess.run(
                [
                    "docker", "exec",
                    self.container_name,
                    "sh", "-lc", command
                ],
                capture_output=True,
                text=True,
                timeout=timeout
            )
        except subprocess.TimeoutExpired:
            raise SandboxError("Command timed out.")

        return {
            "returncode": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr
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