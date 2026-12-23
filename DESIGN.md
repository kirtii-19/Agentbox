# AgentBox Design

## Architecture

AgentBox is a Python-based multi-agent execution framework designed to run agent tool calls inside isolated Docker containers.

The system consists of the following components:

1. **AgentRuntime:** Loads the task and policy configuration, prepares the agent workspace, processes scripted model outputs and coordinates tool execution.
2. **PolicyEngine:** Evaluates tool permissions, checks shell commands against the configured allowlist and identifies calls requiring approval.
3. **WorkspaceTools:** Implements the three supported tools: `read_file`, `write_file` and `shell`.
4. **DockerSandbox:** Creates and manages an isolated Docker container for each agent.
5. **BudgetManager:** Tracks tool-call counts and elapsed execution time.
6. **TraceLogger:** Records model outputs, tool calls, policy decisions and tool results.

The CLI supports running a single agent or multiple agents concurrently. Each agent receives its own workspace and Docker container.

The scripted model reads predefined steps from a JSON task file. A step can contain either text output or a tool call. The runtime processes these steps until the script is exhausted or the execution budget is exceeded.

## Isolation

Each agent runs inside a separate Docker container.

The container is configured with:

- `--network none` to disable network access.
- `--read-only` to make the container root filesystem read-only.
- `--cap-drop ALL` to remove Linux capabilities.
- `no-new-privileges` to prevent privilege escalation through executable privilege changes.
- Process, memory and CPU limits.
- A temporary filesystem for `/tmp`.
- A writable bind mount containing only the agent's assigned workspace.

The Docker socket is not mounted inside the container.

The workspace is the only persistent writable host directory exposed to the container. This limits the impact of file operations and shell commands performed by an agent.

Application-level path validation additionally rejects absolute paths and parent-directory traversal in file-tool requests.

## Policy Enforcement

AgentBox uses a YAML configuration file to define tool permissions and execution budgets.

The policy supports:

- An allowlist of permitted tools.
- An allowlist of shell commands.
- Tools requiring human approval.
- Maximum tool-call counts.
- Maximum execution time.

Before executing a tool call, the runtime records the request and evaluates it through the PolicyEngine.

Blocked calls are recorded and returned as tool errors. They count towards the tool-call budget, and execution continues unless the budget is exhausted.

Calls requiring approval are identified by the policy engine and are not treated as ordinary permitted calls.

The budget manager uses a monotonic clock to track elapsed time and prevent execution beyond the configured time budget.

## Known Weaknesses

The current implementation has several limitations:

- Allowing interpreters such as `python3` permits arbitrary code execution inside the container. Command allowlisting alone is not a complete security boundary.
- Application-level path validation needs additional symlink-aware checks to prevent paths from resolving outside the workspace.
- Some filesystem, network and execution settings present in the YAML configuration are not yet enforced by the runtime.
- Shell output and file operations need stronger size limits to prevent excessive resource consumption.
- The current implementation does not provide a complete interactive human approval workflow.
- Docker isolation reduces exposure but does not eliminate vulnerabilities in the container runtime, host kernel or Docker configuration.
- The scripted model does not adapt its next response based on tool results.

## What I Would Do Next

If extending AgentBox, I would prioritize:

1. Implement symlink-safe path resolution and stricter filesystem validation.
2. Enforce configurable file-size, output-size and execution-time limits.
3. Replace unrestricted interpreter execution with safer command-specific execution controls.
4. Add a complete human approval workflow for sensitive operations.
5. Improve trace integrity and provide structured execution summaries.
6. Add more adversarial tests covering prompt injection, budget abuse, file injection and multi-step attacks.
7. Validate the complete setup on a fresh Ubuntu 24.04 environment.

The long-term goal is to make AgentBox a more reliable execution environment for autonomous agents while maintaining clear boundaries between agent workspaces and the host system.