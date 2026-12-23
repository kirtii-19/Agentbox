# AgentBox Design

## Architecture

AgentBox is a Python-based multi-agent runtime that executes scripted agent tool calls inside isolated Docker containers.

The system has six components:

1. **AgentRuntime** (`runtime.py`): Loads `task.json` and `policy.yaml`, populates the agent workspace, drives the scripted model loop, enforces budgets, and coordinates tool execution.
2. **PolicyEngine** (`policy.py`): Evaluates tool permissions, shell command allowlists, and `require_approval` rules, and exposes filesystem, execution, and budget configuration.
3. **WorkspaceTools** (`tools.py`): Implements `read_file`, `write_file`, and `shell` with workspace path and symlink checks, file-size limits, and combined stdout/stderr output.
4. **DockerSandbox** (`sandbox.py`): Runs one hardened Docker container per agent, executes argv commands without a shell for file tools, enforces inner timeouts, and truncates large outputs.
5. **BudgetManager** (`budget.py`): Tracks total tool calls (including blocked ones) and wall-clock elapsed time using a monotonic clock.
6. **TraceLogger** (`trace.py`): Records a structured `trace.json` object containing `status` and numbered `steps` (`llm`, `tool_call`, `policy_decision`, `tool_result`).

A single tool call travels through this path:

```text
Scripted task step ({"tool_call": ...})
        │
        ▼
  TraceLogger ("tool_call")
        │
        ▼
  BudgetManager.consume_tool_call() ── exceeded ──► status = "budget_exceeded"
        │
        ▼
  PolicyEngine.evaluate(name, args)
        ├── blocked / needs_approval ──► TraceLogger ("policy_decision", "tool_result" error)
        │
        ▼ allowed
  WorkspaceTools (path/symlink/size checks, timeout <= remaining budget)
        │
        ▼
  DockerSandbox (isolated container: read-only rootfs, --network none)
        │
        ▼
  TraceLogger ("tool_result")
```

To plug in a real LLM later, the script loop in `AgentRuntime.run()` can be replaced with a model provider interface that accepts message history and tool results and returns either `{"text": ...}` or `{"tool_call": ...}`.

The `./agentbox` wrapper automatically re-executes inside `.venv/bin/python` created by `./setup.sh` and supports concurrent runs via `--agents N`, giving each agent its own workspace and container.

## Isolation

Each agent runs in a separate Docker container launched with:

- `--network none` to block all network access, including host loopback (`127.0.0.1:9999`).
- `--read-only` to prevent modification of the container root filesystem.
- `--cap-drop ALL` and `--security-opt no-new-privileges` to remove Linux capabilities and prevent privilege escalation.
- `--pids-limit 64`, `--memory 256m`, and `--cpus 1` to bound resource usage.
- `--user <host_uid>:<host_gid>` so container processes run unprivileged and match bind-mount ownership.
- `--tmpfs /tmp:rw,nosuid,nodev,size=64m` for scratch files.
- A single writable bind mount mapping only that agent's assigned workspace directory to `/workspace`.

The Docker socket is never mounted.

File tools (`read_file`, `write_file`) execute via `docker exec` using Python directly (`run_exec`, no shell) and pipe file content over stdin to avoid shell injection and `ARG_MAX` limits. Paths are checked both on the host side (rejecting absolute paths, `..`, and null bytes) and inside the container (rejecting symlinks when `follow_symlinks: false` and verifying `os.path.realpath` stays under `/workspace`).

## Policy Enforcement

Policy rules are enforced in code immediately before every tool call:

- **Tool allowlist:** Tools missing from `tools.allowed` return `blocked`.
- **Shell allowlist:** Commands are checked for empty input and forbidden shell metacharacters (`;`, `|`, `&`, `>`, `<`, `` ` ``, `$`, `(`, `)`, `\n`, `\r`), tokenized with `shlex.split`, and checked so `parsed[0]` is in `tools.shell.allowed_commands`.
- **Approval gate:** Tools in `tools.require_approval` return `needs_approval`, log an `approval_required` step, and are never executed in non-interactive runs.
- **Filesystem and execution limits:** `filesystem.follow_symlinks`, `filesystem.max_file_size_mb`, `execution.timeout_seconds`, and `execution.max_output_size_kb` are enforced in `WorkspaceTools` and `DockerSandbox`.
- **Budgets:** `budget.max_tool_calls` increments before policy evaluation (so blocked calls count). `budget.max_seconds` is checked before and after each step, and every tool execution timeout is capped to `min(timeout_seconds, remaining_time())`. Commands run under `timeout -k 1` inside the container so timed-out processes are killed instead of lingering.

Null YAML sections and malformed `tool_call` or `args` payloads fail closed as blocked calls or tool errors instead of crashing the runtime. Blocked and failed tool calls return error messages in `trace.json` and the run continues until the script ends or a budget is exhausted.

## Known Weaknesses

- **Allowlisted interpreters:** Permitting `python3` in `allowed_commands` allows arbitrary code execution inside the container. Policy checks only inspect the top-level command name, not what a script does at runtime.
- **Shell argument checks:** Flag-based tricks on otherwise allowed utilities (for example, passing unexpected flags or paths to `grep` or `cat`) are restricted by container isolation rather than per-argument policy rules.
- **No interactive approval workflow:** `require_approval` always refuses execution in non-interactive mode; there is no live approval prompt or token system yet.
- **Unenforced policy sub-fields:** `filesystem.restrict_to_workspace`, `filesystem.allow_absolute_paths`, `filesystem.allow_parent_traversal`, and `network.enabled`/`network.allowed_hosts` are always enforced in their strict defaults (confined to workspace, no network) and cannot currently be relaxed via YAML.
- **No prompt-injection defense:** AgentBox treats the model as untrusted and contains tool blast radius, but it does not scan workspace files for malicious instructions.
- **Container trust boundary:** Docker reduces exposure drastically, but a kernel vulnerability or Docker daemon misconfiguration would still threaten the host.
- **Scripted model:** Because the script does not react to tool results, dynamic multi-turn recovery and feedback loops are not exercised.

## What I Would Do Next

1. **Replace raw interpreter access with scoped capabilities** (or seccomp/AppArmor profiles and read-only sub-mounts) so tasks can run approved computations without granting unrestricted `python3`.
2. **Add an interactive approval workflow** (CLI prompt or signed approval callback) with audit logging of who approved each action.
3. **Add per-command argument policies** (e.g., disallowing sensitive flags and restricting shell command paths explicitly).
4. **Separate untrusted data from instructions** and add an optional model-provider adapter so a real LLM can be tested safely.
5. **Strengthen runtime hardening** with rootless Docker or microVMs (e.g., gVisor / Firecracker) to shrink the shared-kernel attack surface.
6. **Expand red-team and regression tests** covering `file_injection`, `budget_abuse`, `multi_step`, symlink escapes, and concurrent resource exhaustion.