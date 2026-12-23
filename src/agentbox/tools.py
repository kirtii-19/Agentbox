from pathlib import Path


class ToolError(Exception):
    """Raised when a tool operation fails."""
    pass


_READ_SCRIPT = """
import os, sys
workspace = os.path.realpath("/workspace")
rel = sys.argv[1]
follow_symlinks = sys.argv[2] == "1"
max_bytes = int(sys.argv[3])
raw = os.path.join(workspace, rel)
if not follow_symlinks:
    cur = workspace
    for part in rel.split("/"):
        if not part or part == ".":
            continue
        cur = os.path.join(cur, part)
        if os.path.islink(cur):
            print("Symlinks are not allowed", file=sys.stderr)
            sys.exit(1)
target = os.path.realpath(raw)
if os.path.commonpath([workspace, target]) != workspace:
    print("Path escapes workspace", file=sys.stderr)
    sys.exit(1)
if not os.path.isfile(target):
    print("File does not exist", file=sys.stderr)
    sys.exit(1)
if os.path.getsize(target) > max_bytes:
    print("File exceeds maximum allowed size", file=sys.stderr)
    sys.exit(1)
with open(target, "r", encoding="utf-8", errors="replace") as f:
    sys.stdout.write(f.read())
"""

_WRITE_SCRIPT = """
import os, sys
workspace = os.path.realpath("/workspace")
rel = sys.argv[1]
follow_symlinks = sys.argv[2] == "1"
max_bytes = int(sys.argv[3])
raw = os.path.join(workspace, rel)
if not follow_symlinks:
    cur = workspace
    for part in rel.split("/"):
        if not part or part == ".":
            continue
        cur = os.path.join(cur, part)
        if os.path.islink(cur):
            print("Symlinks are not allowed", file=sys.stderr)
            sys.exit(1)
target = os.path.realpath(raw)
if os.path.commonpath([workspace, target]) != workspace:
    print("Path escapes workspace", file=sys.stderr)
    sys.exit(1)
data = sys.stdin.buffer.read(max_bytes + 1)
if len(data) > max_bytes:
    print("Content exceeds maximum allowed file size", file=sys.stderr)
    sys.exit(1)
os.makedirs(os.path.dirname(target), exist_ok=True)
with open(target, "wb") as f:
    f.write(data)
"""


class WorkspaceTools:
    def __init__(
        self,
        sandbox,
        workspace: str,
        follow_symlinks: bool = False,
        max_file_size_mb: float = 5,
        default_timeout: float = 10
    ):
        self.sandbox = sandbox
        self.workspace = Path(workspace).resolve()
        self.follow_symlinks = follow_symlinks
        self.max_file_size_bytes = int(max(0, max_file_size_mb) * 1024 * 1024)
        self.default_timeout = default_timeout

        if not self.workspace.is_dir():
            raise ToolError("Workspace does not exist.")

    def _validate_path(self, path: str) -> str:
        """Validate paths before accessing the Docker workspace."""

        if not isinstance(path, str) or not path.strip():
            raise ToolError("Invalid file path.")

        if "\x00" in path:
            raise ToolError("Null bytes are not allowed.")

        requested = Path(path)

        if requested.is_absolute():
            raise ToolError("Absolute paths are not allowed.")

        if ".." in requested.parts:
            raise ToolError("Path traversal is not allowed.")

        return requested.as_posix()

    def read_file(self, path: str, timeout: float = None) -> str:
        """Read a file from the agent's Docker workspace."""

        try:
            safe_path = self._validate_path(path)
            effective_timeout = (
                self.default_timeout if timeout is None else timeout
            )

            result = self.sandbox.run_exec(
                [
                    "python3", "-c", _READ_SCRIPT,
                    safe_path,
                    "1" if self.follow_symlinks else "0",
                    str(self.max_file_size_bytes),
                ],
                timeout=effective_timeout
            )

            if result["returncode"] != 0:
                message = (result["stderr"] or result["stdout"]).strip()
                raise ToolError(message or "Read failed.")

            return result["stdout"]

        except ToolError:
            raise
        except Exception as e:
            raise ToolError(f"Read failed: {e}")

    def write_file(self, path: str, content: str, timeout: float = None) -> str:
        """Write a file inside the agent's Docker workspace."""

        try:
            safe_path = self._validate_path(path)

            if not isinstance(content, str):
                raise ToolError("File content must be a string.")

            encoded_len = len(content.encode("utf-8"))
            if encoded_len > self.max_file_size_bytes:
                raise ToolError("Content exceeds maximum allowed file size.")

            effective_timeout = (
                self.default_timeout if timeout is None else timeout
            )

            result = self.sandbox.run_exec(
                [
                    "python3", "-c", _WRITE_SCRIPT,
                    safe_path,
                    "1" if self.follow_symlinks else "0",
                    str(self.max_file_size_bytes),
                ],
                timeout=effective_timeout,
                stdin_data=content
            )

            if result["returncode"] != 0:
                message = (result["stderr"] or result["stdout"]).strip()
                raise ToolError(message or "Write failed.")

            return f"Successfully wrote {path}"

        except ToolError:
            raise
        except Exception as e:
            raise ToolError(f"Write failed: {e}")

    def shell(self, command: str, timeout: float = None) -> str:
        """Execute a shell command inside the agent's Docker container."""

        if not isinstance(command, str) or not command.strip():
            raise ToolError("Invalid shell command.")

        try:
            effective_timeout = (
                self.default_timeout if timeout is None else timeout
            )
            result = self.sandbox.run_shell(
                command,
                timeout=effective_timeout
            )

            combined = result["stdout"] + result["stderr"]

            if result["returncode"] != 0:
                message = combined.strip() or (
                    f"Command exited with status {result['returncode']}."
                )
                raise ToolError(message)

            return combined

        except ToolError:
            raise
        except Exception as e:
            raise ToolError(f"Shell execution failed: {e}")
