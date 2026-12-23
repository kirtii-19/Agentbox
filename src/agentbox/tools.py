
import base64
import shlex
from pathlib import Path


class ToolError(Exception):
    """Raised when a tool operation fails."""
    pass


class WorkspaceTools:
    def __init__(self, sandbox, workspace: str):
        self.sandbox = sandbox
        self.workspace = Path(workspace).resolve()

        if not self.workspace.is_dir():
            raise ToolError("Workspace does not exist.")

    def _validate_path(self, path: str) -> str:
        """Validate paths before accessing the Docker workspace."""

        if not isinstance(path, str) or not path.strip():
            raise ToolError("Invalid file path.")

        requested = Path(path)

        if requested.is_absolute():
            raise ToolError("Absolute paths are not allowed.")

        if ".." in requested.parts:
            raise ToolError("Path traversal is not allowed.")

        if "\x00" in path:
            raise ToolError("Null bytes are not allowed.")

        return requested.as_posix()

    def read_file(self, path: str) -> str:
        """Read a file from the agent's Docker workspace."""

        try:
            safe_path = self._validate_path(path)

            docker_path = "/workspace/" + safe_path

            command = (
                f"if [ -f {shlex.quote(docker_path)} ]; then "
                f"cat -- {shlex.quote(docker_path)}; "
                f"else echo 'File does not exist' >&2; exit 1; fi"
            )

            result = self.sandbox.run_shell(command)

            if result["returncode"] != 0:
                raise ToolError(result["stderr"].strip())

            return result["stdout"]

        except ToolError:
            raise
        except Exception as e:
            raise ToolError(f"Read failed: {e}")

    def write_file(self, path: str, content: str) -> str:
        """Write a file inside the agent's Docker workspace."""

        try:
            safe_path = self._validate_path(path)

            if not isinstance(content, str):
                raise ToolError("File content must be a string.")

            docker_path = "/workspace/" + safe_path

            encoded = base64.b64encode(
                content.encode("utf-8")
            ).decode("ascii")

            parent = shlex.quote(str(Path(safe_path).parent))

            command = (
                f"mkdir -p -- {parent} && "
                f"printf '%s' {shlex.quote(encoded)} | "
                f"base64 -d > {shlex.quote(docker_path)}"
            )

            result = self.sandbox.run_shell(command)

            if result["returncode"] != 0:
                raise ToolError(result["stderr"].strip())

            return f"Successfully wrote {path}"

        except ToolError:
            raise
        except Exception as e:
            raise ToolError(f"Write failed: {e}")

    def shell(self, command: str) -> str:
        """Execute a shell command inside the agent's Docker container."""

        if not isinstance(command, str) or not command.strip():
            raise ToolError("Invalid shell command.")

        try:
            result = self.sandbox.run_shell(command)

            if result["returncode"] != 0:
                raise ToolError(result["stderr"].strip())

            return result["stdout"]

        except ToolError:
            raise
        except Exception as e:
            raise ToolError(f"Shell execution failed: {e}")
