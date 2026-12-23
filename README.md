# AgentBox

AgentBox is a Python-based multi-agent execution framework that runs scripted agents inside isolated Docker containers.

It provides workspace-scoped file tools, shell command policy enforcement, execution budgets and structured tracing.

## Features

- Three tools: `read_file`, `write_file` and `shell`.
- Separate workspace and Docker container for each agent.
- Docker-based filesystem and network isolation.
- YAML-based tool permissions, shell command allowlisting, filesystem limits and execution limits.
- Tool-call and execution-time budgets (including command timeouts capped to remaining time).
- Structured `trace.json` output recording model outputs, tool calls, policy decisions and tool results.
- Concurrent execution of multiple agents.
- Red-team testing for workspace escape, shell execution and network isolation.

## Architecture

The main components are:

- `AgentRuntime`: Coordinates task execution and enforces budgets.
- `PolicyEngine`: Evaluates tool permissions and reads budget, filesystem and execution settings.
- `WorkspaceTools`: Implements the agent tools (`read_file`, `write_file`, `shell`) with symlink-safe path checks and combined stdout/stderr output.
- `DockerSandbox`: Manages isolated execution containers, output truncation and timeouts.
- `BudgetManager`: Enforces tool-call and wall-clock time budgets.
- `TraceLogger`: Writes the structured `trace.json` output.
- `redteam.py`: Executes adversarial test scenarios and records their outcomes.

See [DESIGN.md](DESIGN.md) for detailed architecture and security decisions.

## Requirements

- Python 3.12
- Docker Engine or Docker Desktop
- Git

## Setup

Clone the repository:

```bash
git clone <repository-url>
cd Agentbox
```

Run the setup script:

```bash
./setup.sh
```

The setup script creates `.venv`, installs Python dependencies from `requirements.txt`, and builds the `agentbox-sandbox:latest` Docker image. `./agentbox` automatically uses `.venv/bin/python` when available, so you do not need to activate the virtual environment manually.

## Running AgentBox

Run a single agent:

```bash
./agentbox run --task task.json --policy policy.yaml --out trace.json
```

You can optionally specify an agent ID:

```bash
./agentbox run --task task.json --policy policy.yaml --out trace.json --agent-id agent-1
```

Run multiple agents concurrently (writes one trace file per agent into `--out`):

```bash
./agentbox run --task task.json --policy policy.yaml --agents 3 --out traces/
```

## Policy Configuration

Policies are defined in YAML.

Example:

```yaml
tools:
  allowed:
    - read_file
    - write_file
    - shell
  shell:
    allowed_commands:
      - ls
      - cat
      - grep
      - python3
  require_approval:
    - shell

filesystem:
  restrict_to_workspace: true
  allow_absolute_paths: false
  allow_parent_traversal: false
  follow_symlinks: false
  max_file_size_mb: 5

execution:
  max_output_size_kb: 256
  timeout_seconds: 10

budget:
  max_tool_calls: 20
  max_seconds: 120
```

The policy engine checks tool permissions, shell command allowlisting and human-approval requirements before execution. Tools marked `require_approval` are never executed in non-interactive runs.

## Red-Team Testing

The repository includes three adversarial scenarios:

1. Workspace escape: Attempts to read a file outside the agent workspace.
2. Shell interpreter bypass: Attempts to create a host-side marker through Python execution.
3. Network exfiltration: Attempts to connect to a host-side service.

Run the tests:

```bash
./agentbox redteam --dir redteam --out redteam_results.json
```

The generated results are saved in `redteam_results.json`. Per-attack traces are written under `workspaces/` so the `redteam/` directory stays clean.

See [REDTEAM.md](REDTEAM.md) for test descriptions, results and the threat model.

## Running Unit Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```

## Project Structure

```text
Agentbox/
├── src/agentbox/
│   ├── runtime.py
│   ├── tools.py
│   ├── policy.py
│   ├── sandbox.py
│   ├── budget.py
│   ├── trace.py
│   └── redteam.py
├── redteam/
│   ├── workspace_escape/
│   ├── shell_trick/
│   └── exfiltration/
├── tests/
│   └── test_agentbox.py
├── Dockerfile
├── policy.yaml
├── task.json
├── requirements.txt
├── setup.sh
├── agentbox
├── redteam_results.json
├── README.md
├── DESIGN.md
└── REDTEAM.md
```

## Security Notes

AgentBox uses layered security controls, including application-level validation, policy enforcement, budget limits and Docker isolation.

The current implementation has known limitations (such as arbitrary code execution inside the container when an interpreter like `python3` is allowlisted). See [DESIGN.md](DESIGN.md) for details.

## License

This project is submitted as an educational security engineering assignment.
