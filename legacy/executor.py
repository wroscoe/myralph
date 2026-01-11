"""Main execution loop for Ralph Task Runner."""

import json
import os
import subprocess
import time
from datetime import datetime
from typing import Any

from anthropic import Anthropic
from rich.console import Console

from state import (
    add_task_history,
    are_dependencies_complete,
    get_task_by_id,
    has_failed_dependency,
    save_state,
    update_task_status,
)
from summarizer import summarize_error
from tools import BashResult, ToolContext, read_file, run_bash, write_file, get_background_manager, check_output, get_free_port

# Model mapping based on task difficulty
# Use Sonnet for everything except the most basic tasks to avoid
# issues with complex reasoning (port detection, error interpretation, etc.)
DIFFICULTY_MODELS = {
    "junior": "claude-3-5-haiku-20241022",
    "competent": "claude-sonnet-4-20250514",
    "master": "claude-sonnet-4-20250514",  # Sonnet handles most tasks well
}
DEFAULT_MODEL = "claude-sonnet-4-20250514"  # Default if no difficulty specified

# Pricing per 1M tokens (input, output)
MODEL_PRICING = {
    "claude-3-5-haiku-20241022": (0.80, 4.00),
    "claude-sonnet-4-20250514": (3.00, 15.00),
    "claude-opus-4-20250514": (15.00, 75.00),
}


def cleanup_spawned_processes() -> None:
    """Kill any server processes that might be lingering from previous tasks.

    This prevents port conflicts between tasks when one task starts a server
    and a later task needs to test or restart it.
    """
    # First, clean up any background processes managed by Ralph
    bg_manager = get_background_manager()
    bg_manager.cleanup_all()

    # Also kill common server process patterns (in case started outside Ralph)
    patterns = [
        "python3 server.py",
        "python server.py",
        "python3 -m http.server",
        "python -m http.server",
    ]
    for pattern in patterns:
        subprocess.run(
            ["pkill", "-f", pattern],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    # Give ports time to release
    time.sleep(1)


def calculate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    """Calculate cost in USD for a request."""
    input_price, output_price = MODEL_PRICING.get(model, (3.00, 15.00))
    return (input_tokens * input_price + output_tokens * output_price) / 1_000_000

console = Console()


class RequestLogger:
    """Logs Claude API requests and responses to numbered JSON files."""

    def __init__(self, log_dir: str | None = None):
        self.log_dir = log_dir
        self.request_count = 0
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)
            # Find the highest existing request number to continue from
            existing = [f for f in os.listdir(log_dir) if f.startswith("request_") and f.endswith(".json")]
            if existing:
                numbers = [int(f.split("_")[1].split(".")[0]) for f in existing]
                self.request_count = max(numbers)

    def log(self, request_data: dict[str, Any], response_data: dict[str, Any], task_id: int) -> None:
        """Save a request/response pair to a JSON file."""
        if not self.log_dir:
            return

        self.request_count += 1
        log_entry = {
            "request_number": self.request_count,
            "timestamp": datetime.now().isoformat(),
            "task_id": task_id,
            "request": request_data,
            "response": response_data,
        }

        filename = os.path.join(self.log_dir, f"request_{self.request_count:04d}.json")
        with open(filename, "w") as f:
            json.dump(log_entry, f, indent=2, default=str)

        console.print(f"[dim]Logged request #{self.request_count} to {filename}[/dim]")


def get_model_for_task(task: dict[str, Any]) -> str:
    """Get the appropriate model based on task difficulty."""
    difficulty = task.get("difficulty", "competent")
    return DIFFICULTY_MODELS.get(difficulty, DEFAULT_MODEL)

# Tool definitions for Claude
TOOLS = [
    {
        "name": "run_bash",
        "description": "Execute a bash command. Default timeout is 15s. Set background=true for long-running processes like servers.",
        "input_schema": {
            "type": "object",
            "properties": {
                "command": {
                    "type": "string",
                    "description": "The bash command to execute",
                },
                "timeout": {
                    "type": "integer",
                    "description": "Timeout in seconds (default 15, max 60). Set to 30-45 for server testing.",
                },
                "background": {
                    "type": "boolean",
                    "description": "If true, run in background and return immediately with a process_id. Use for servers.",
                },
            },
            "required": ["command"],
        },
    },
    {
        "name": "write_file",
        "description": "Write content to a file. Creates parent directories if needed. Use this instead of echo/cat for creating files with complex content.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "The file path to write to",
                },
                "content": {
                    "type": "string",
                    "description": "The content to write to the file",
                },
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "read_file",
        "description": "Read content from a file. Use this to inspect file contents.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "The file path to read",
                },
                "start_line": {
                    "type": "integer",
                    "description": "First line to read (1-indexed, default 1)",
                },
                "end_line": {
                    "type": "integer",
                    "description": "Last line to read (inclusive)",
                },
            },
            "required": ["path"],
        },
    },
    {
        "name": "task_complete",
        "description": "Mark the current task as successfully completed. ONLY call this when the task objective is VERIFIED and WORKING. Never call this if something failed or isn't working.",
        "input_schema": {
            "type": "object",
            "properties": {
                "summary": {
                    "type": "string",
                    "description": "Brief summary of what was accomplished and how it was verified",
                }
            },
            "required": ["summary"],
        },
    },
    {
        "name": "task_failed",
        "description": "Mark the current task as failed when you cannot complete it after multiple attempts. Use this instead of task_complete when something isn't working.",
        "input_schema": {
            "type": "object",
            "properties": {
                "reason": {
                    "type": "string",
                    "description": "Why the task cannot be completed - what failed and what was tried",
                }
            },
            "required": ["reason"],
        },
    },
    {
        "name": "check_output",
        "description": "Read stdout/stderr from a background process started with run_bash(background=true)",
        "input_schema": {
            "type": "object",
            "properties": {
                "process_id": {
                    "type": "string",
                    "description": "The process_id from run_bash(background=true)",
                }
            },
            "required": ["process_id"],
        },
    },
    {
        "name": "kill_background",
        "description": "Kill a background process",
        "input_schema": {
            "type": "object",
            "properties": {
                "process_id": {
                    "type": "string",
                    "description": "The process_id to kill",
                }
            },
            "required": ["process_id"],
        },
    },
    {
        "name": "list_background",
        "description": "List all background processes and their status",
        "input_schema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "get_free_port",
        "description": "Find an available port starting from a given port. Use when 'Address already in use' errors occur.",
        "input_schema": {
            "type": "object",
            "properties": {
                "start_port": {
                    "type": "integer",
                    "description": "Port to start searching from (default 8080)",
                }
            },
        },
    },
]

EXECUTOR_SYSTEM_PROMPT = """You are a DevOps Engineer executing tasks step by step.

Your job is to complete the current task by running commands and writing files. You have these tools:
- run_bash: Execute shell commands (default 15s timeout). Use background=true for servers.
- write_file: Create/overwrite files
- read_file: Read file contents
- check_output: Read output from a background process started with run_bash(background=true)
- kill_background: Stop a background process
- list_background: List all background processes
- get_free_port: Find an available port (use when 'Address already in use' errors occur)
- task_complete: Mark task as SUCCESSFULLY done (only when VERIFIED working)
- task_failed: Mark task as FAILED (when you cannot complete it)

WHEN TO CALL task_complete (CRITICAL):
Call task_complete IMMEDIATELY when you have ONE successful verification. Examples:
- Created a file? Verified it exists with ls or cat? -> task_complete
- Server returns expected response from curl? -> task_complete
- grep/cat shows expected content? -> task_complete
DO NOT keep testing after success. ONE verification is enough. Be efficient with turns.

WHEN TO CALL task_failed:
- If you've tried 3 different approaches and none work -> task_failed
- If something is fundamentally broken and can't be fixed -> task_failed
- Never say "Unable to..." and then call task_complete - that's contradictory

General Rules:
1. Verify your work ONCE, then immediately call task_complete or task_failed.
2. Work incrementally - do one thing, verify once, move on.
3. If a command fails, try a different approach (max 3 attempts).
4. Be concise - focus on actions, not explanations.
5. Use python3 (not python) for Python commands.
6. NEVER change requirements (like port numbers) unless explicitly told to. If port 8080 is specified, use 8080.
7. DO NOT use 'cd /path && command' - the working directory is already set correctly.

EXIT CODE REFERENCE:
- 0: Success
- 1: General error
- 124: Command timed out
- -15 (or 143): Process killed by SIGTERM - this is NORMAL when using pkill
When testing servers with pkill, exit code -15 means cleanup worked. Check stdout for actual results.

SERVER TESTING - Use run_bash(background=true):
1. First check if server is already running: `curl -s http://localhost:PORT/health`
2. If not running: run_bash("python3 server.py", background=true) -> returns process_id
3. Wait 2s with run_bash("sleep 2"), then check_output(process_id) to check for errors
4. Run your tests with curl via run_bash
5. Use kill_background when done testing

Example workflow:
1. run_bash("python3 server.py", background=true) -> returns bg_1
2. run_bash("sleep 2")
3. check_output("bg_1") -> check it's running
4. run_bash("curl -s -H 'Connection: close' http://localhost:8080/health") -> test endpoint
5. run_bash("curl -s -H 'Connection: close' http://localhost:8080/") -> test static files
6. run_bash("sleep 1") -> IMPORTANT: let connections fully close
7. kill_background("bg_1") -> cleanup
8. If tests passed, call task_complete

IMPORTANT - Avoid TCP TIME_WAIT issues:
- When creating Python servers, ALWAYS add `socketserver.TCPServer.allow_reuse_address = True` before creating the TCPServer. This allows immediate port reuse.
- Use `curl -s` for GET requests (NOT curl -I which does HEAD)
- If you get "Address already in use", use get_free_port(8080) to find the next available port

DO NOT use '&' in run_bash for servers - it won't work. Use run_bash(background=true) instead."""


def get_environment_context() -> str:
    """Gather environment context like used ports and running processes."""
    context_parts = []

    # Get listening ports
    try:
        result = subprocess.run(
            ["ss", "-tlnp"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0:
            lines = result.stdout.strip().split("\n")
            # Parse listening ports
            ports = []
            for line in lines[1:]:  # Skip header
                parts = line.split()
                if len(parts) >= 4:
                    # Extract port from address like *:8000 or 0.0.0.0:8000
                    addr = parts[3]
                    if ":" in addr:
                        port = addr.rsplit(":", 1)[-1]
                        if port.isdigit():
                            ports.append(port)
            if ports:
                context_parts.append(f"Ports already in use: {', '.join(sorted(set(ports), key=int))}")
    except Exception:
        pass

    # Get relevant running processes (python, node, etc.)
    try:
        result = subprocess.run(
            ["pgrep", "-af", "python|node|npm|java"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0 and result.stdout.strip():
            procs = result.stdout.strip().split("\n")[:5]  # Limit to 5
            context_parts.append(f"Running processes: {len(procs)} relevant")
    except Exception:
        pass

    return "\n".join(context_parts) if context_parts else ""


def build_executor_prompt(task: dict[str, Any], context: ToolContext, repo_map: str | None = None) -> str:
    """Build the prompt for the executor with task context."""
    history_text = ""
    if task.get("history"):
        history_text = "\n**Past Failures (learn from these):**\n"
        for h in task["history"]:
            history_text += f"- Attempt {h['attempt']}: `{h['command']}` -> {h['lesson']}\n"

    repo_map_text = ""
    if repo_map:
        repo_map_text = f"\n**Codebase Overview:**\n{repo_map}\n"

    # Get environment context (used ports, running processes)
    env_context = get_environment_context()
    env_text = ""
    if env_context:
        env_text = f"\n**Environment:**\n{env_context}\n"

    return f"""**Current Task:** {task['title']}
**Description:** {task['description']}
**Working Directory:** {context.cwd}
**Attempts so far:** {task.get('attempts', 0)}
{history_text}{repo_map_text}{env_text}
Execute the necessary commands to complete this task. Remember to verify your work before marking complete."""


def select_next_task(state: dict[str, Any]) -> dict[str, Any] | None:
    """Select the next task to execute.

    Returns the highest priority pending task whose dependencies are all complete.
    """
    for task in state["tasks"]:
        if task["status"] == "pending":
            # Check if any dependency failed - if so, skip this task
            if has_failed_dependency(state, task):
                task["status"] = "skipped"
                console.print(
                    f"[yellow]Skipping task {task['id']}: {task['title']} (dependency failed)[/yellow]"
                )
                continue

            # Check if dependencies are complete
            if are_dependencies_complete(state, task):
                return task

    return None


def mark_dependents_skipped(state: dict[str, Any], failed_task_id: int) -> None:
    """Mark all tasks that depend on a failed task as skipped."""
    for task in state["tasks"]:
        if task["status"] == "pending" and failed_task_id in task.get(
            "dependencies", []
        ):
            task["status"] = "skipped"
            console.print(
                f"[yellow]Skipping task {task['id']}: {task['title']} (depends on failed task {failed_task_id})[/yellow]"
            )
            # Recursively skip dependents
            mark_dependents_skipped(state, task["id"])


DEFAULT_TIMEOUT = 15  # Default timeout for bash commands
MAX_TIMEOUT = 60  # Maximum allowed timeout
ESCALATION_TURN = 10  # After this many turns, escalate to Opus for analysis
OPUS_MODEL = "claude-opus-4-20250514"

ESCALATION_PROMPT = """You are a Senior DevOps Consultant called in to help debug a stuck task.

Review the conversation history below. The task has been running for {turn_count} turns without completing.

Your job is to:
1. Identify what's going wrong - why is the task stuck?
2. Identify any patterns of repeated failures or loops
3. Suggest exactly 3 specific, actionable approaches to try

Be concise and direct. Focus on ROOT CAUSES, not symptoms.

Format your response as:
## Analysis
[1-2 sentences on what's wrong]

## Three Approaches to Try
1. [First specific approach]
2. [Second specific approach]
3. [Third specific approach]
"""


def get_opus_analysis(
    messages: list[dict],
    task: dict[str, Any],
    turn_count: int,
    client: Anthropic,
    logger: "RequestLogger | None" = None,
) -> str:
    """Call Opus to analyze a stuck task and suggest approaches."""
    # Build a summary of the conversation for Opus
    conversation_summary = f"Task: {task['title']}\nDescription: {task['description']}\n\n"
    conversation_summary += "Recent conversation:\n"

    # Include last 10 messages for context
    for msg in messages[-10:]:
        role = msg.get("role", "unknown")
        content = msg.get("content", "")
        if isinstance(content, list):
            # Handle tool results
            content = str(content)[:500]
        elif isinstance(content, str):
            content = content[:500]
        conversation_summary += f"\n[{role}]: {content}...\n"

    request_data = {
        "model": OPUS_MODEL,
        "max_tokens": 1024,
        "system": ESCALATION_PROMPT.format(turn_count=turn_count),
        "messages": [{"role": "user", "content": conversation_summary}],
    }

    response = client.messages.create(**request_data)

    # Log the escalation request
    if logger:
        logger.log(request_data, response.model_dump(), task["id"])

    # Extract text from response
    analysis = ""
    for block in response.content:
        if hasattr(block, "text"):
            analysis += block.text

    return analysis


def execute_tool(
    tool_name: str,
    tool_input: dict[str, Any],
    context: ToolContext,
    max_timeout: int,
) -> tuple[bool, str, str | None]:
    """Execute a tool and return the result.

    Returns:
        Tuple of (success, result_text, command_for_history)
    """
    if tool_name == "run_bash":
        command = tool_input["command"]
        background = tool_input.get("background", False)
        # Use tool-specified timeout, clamped to max
        timeout = min(tool_input.get("timeout", DEFAULT_TIMEOUT), max_timeout)
        result: BashResult = run_bash(command, context, timeout, background=background)

        output_parts = []
        if result.stdout:
            output_parts.append(f"STDOUT:\n{result.stdout}")
        if result.stderr:
            output_parts.append(f"STDERR:\n{result.stderr}")

        output = "\n".join(output_parts) if output_parts else "(no output)"
        result_text = f"Exit code: {result.exit_code}\n{output}"

        if result.blocked:
            return False, f"BLOCKED: {result.block_reason}\n{result_text}", command

        return result.exit_code == 0, result_text, command if not background else None

    elif tool_name == "write_file":
        success, message = write_file(tool_input["path"], tool_input["content"], context.cwd)
        cmd = f"write_file({tool_input['path']})"
        return success, message, cmd

    elif tool_name == "read_file":
        success, content = read_file(
            tool_input["path"],
            tool_input.get("start_line", 1),
            tool_input.get("end_line"),
            cwd=context.cwd,
        )
        return success, content, None  # read_file doesn't affect task state

    elif tool_name == "task_complete":
        return True, f"Task marked complete: {tool_input.get('summary', '')}", None

    elif tool_name == "task_failed":
        return False, f"Task marked failed: {tool_input.get('reason', '')}", None

    elif tool_name == "check_output":
        success, output = check_output(tool_input["process_id"])
        return success, output, None

    elif tool_name == "kill_background":
        bg_manager = get_background_manager()
        success, message = bg_manager.kill(tool_input["process_id"])
        return success, message, None

    elif tool_name == "list_background":
        bg_manager = get_background_manager()
        return True, bg_manager.list_processes(), None

    elif tool_name == "get_free_port":
        start_port = tool_input.get("start_port", 8080)
        port = get_free_port(start_port)
        if port > 0:
            return True, f"Port {port} is available", None
        return False, "No available ports found", None

    else:
        return False, f"Unknown tool: {tool_name}", None


def execute_task(
    task: dict[str, Any],
    state: dict[str, Any],
    context: ToolContext,
    state_path: str,
    shutdown_flag: list[bool],
    logger: RequestLogger | None = None,
    repo_map: str | None = None,
) -> bool:
    """Execute a single task using the Ralph cycle.

    Returns True if task completed successfully.
    """
    max_retries = state["config"]["max_retries_per_task"]
    timeout = state["config"]["timeout_per_command"]

    # Select model based on task difficulty
    model = get_model_for_task(task)
    difficulty = task.get("difficulty", "competent")
    client = Anthropic()

    task["status"] = "running"
    save_state(state, state_path)

    console.print(f"\n[bold blue]Starting task {task['id']}: {task['title']}[/bold blue]")
    console.print(f"[dim]Difficulty: {difficulty} -> Model: {model}[/dim]")

    # Build initial message
    messages = [{"role": "user", "content": build_executor_prompt(task, context, repo_map)}]

    # Circuit breaker: max API calls per task to prevent infinite loops
    max_turns = 25  # Increased from 20 to handle complex debugging
    turn_count = 0

    while task["attempts"] < max_retries:
        turn_count += 1

        # Display turn counter so operator can see progress/looping
        console.print(f"[bold cyan]Turn {turn_count}/{max_turns}[/bold cyan]")

        # Escalation: At turn 10, call Opus for analysis and suggestions
        if turn_count == ESCALATION_TURN:
            console.print(f"[bold yellow]Turn {ESCALATION_TURN} reached - escalating to Opus for analysis...[/bold yellow]")
            try:
                analysis = get_opus_analysis(messages, task, turn_count, client, logger)
                console.print(f"[bold magenta]Opus Analysis:[/bold magenta]\n{analysis}")

                # Inject Opus analysis as guidance for the executor
                guidance_msg = {
                    "role": "user",
                    "content": f"""ESCALATION: A senior consultant has analyzed your progress and identified issues.

{analysis}

Please try one of these approaches. Be efficient - you have {max_turns - turn_count} turns remaining."""
                }
                messages.append(guidance_msg)

            except Exception as e:
                console.print(f"[yellow]Escalation failed: {e}[/yellow]")

        if turn_count > max_turns:
            console.print(f"[bold red]Max turns ({max_turns}) reached - forcing task failure[/bold red]")
            task["status"] = "failed"
            task["last_error"] = f"Exceeded maximum {max_turns} turns without completion"
            save_state(state, state_path)
            return False

        if shutdown_flag[0]:
            console.print("[yellow]Shutdown requested, pausing task[/yellow]")
            task["status"] = "pending"
            return False

        # Call Claude
        request_data = {
            "model": model,
            "max_tokens": 4096,
            "system": EXECUTOR_SYSTEM_PROMPT,
            "tools": TOOLS,
            "messages": messages,
        }

        try:
            response = client.messages.create(**request_data)
        except Exception as e:
            error_msg = f"API error: {type(e).__name__}: {e}"
            console.print(f"[bold red]{error_msg}[/bold red]")
            # Log the error
            if logger:
                logger.log(request_data, {"error": error_msg}, task["id"])
            task["status"] = "failed"
            save_state(state, state_path)
            return False

        # Log request and response if logger is enabled
        if logger:
            logger.log(request_data, response.model_dump(), task["id"])

        # Display token usage and cost
        usage = response.usage
        cost = calculate_cost(model, usage.input_tokens, usage.output_tokens)
        console.print(
            f"[dim]Tokens: {usage.input_tokens} in / {usage.output_tokens} out | Cost: ${cost:.4f}[/dim]"
        )

        # Process response
        assistant_content = []
        task_completed = False
        last_command = None
        last_failed = False

        for block in response.content:
            if hasattr(block, "text") and block.text:
                console.print(f"[dim]{block.text}[/dim]")
                assistant_content.append({"type": "text", "text": block.text})

            elif block.type == "tool_use":
                tool_name = block.name
                tool_input = block.input

                console.print(f"[cyan]Tool: {tool_name}[/cyan]")
                if tool_name == "run_bash":
                    console.print(f"[cyan]$ {tool_input.get('command', '')}[/cyan]")

                # Execute the tool
                success, result_text, command = execute_tool(
                    tool_name, tool_input, context, timeout
                )

                # Show result
                if success:
                    console.print(f"[green]{result_text[:500]}[/green]")
                else:
                    console.print(f"[red]{result_text[:500]}[/red]")

                assistant_content.append(block.model_dump())

                # Handle task_complete
                if tool_name == "task_complete" and success:
                    task_completed = True
                    task["status"] = "completed"
                    save_state(state, state_path)
                    console.print(
                        f"[bold green]Task {task['id']} completed![/bold green]"
                    )
                    return True

                # Handle task_failed
                if tool_name == "task_failed":
                    task["status"] = "failed"
                    task["last_error"] = tool_input.get("reason", "No reason provided")
                    save_state(state, state_path)
                    console.print(
                        f"[bold red]Task {task['id']} failed: {tool_input.get('reason', '')}[/bold red]"
                    )
                    return False

                # Track for history
                if command:
                    last_command = command
                    last_failed = not success

                # Add tool result to continue conversation
                messages.append({"role": "assistant", "content": assistant_content})
                messages.append({
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": result_text,
                            "is_error": not success,
                        }
                    ],
                })
                assistant_content = []

        # Check if Claude stopped without completing
        if response.stop_reason == "end_turn" and not task_completed:
            # Claude gave up without using task_complete - count as attempt
            task["attempts"] += 1

            if last_command and last_failed:
                # Summarize the error for learning
                lesson = summarize_error(
                    last_command, "", "Task incomplete", 1, client
                )
                add_task_history(
                    state, task["id"], task["attempts"], last_command, 1, lesson
                )
                console.print(f"[yellow]Lesson learned: {lesson}[/yellow]")

            save_state(state, state_path)
            console.print(
                f"[yellow]Attempt {task['attempts']}/{max_retries} - retrying...[/yellow]"
            )

            # Reset messages for fresh attempt with updated history
            task_data = get_task_by_id(state, task["id"])
            messages = [
                {"role": "user", "content": build_executor_prompt(task_data, context, repo_map)}
            ]

    # Max retries exceeded
    task["status"] = "failed"
    save_state(state, state_path)
    console.print(f"[bold red]Task {task['id']} failed after {max_retries} attempts[/bold red]")
    mark_dependents_skipped(state, task["id"])
    save_state(state, state_path)

    return False


def run_loop(
    state: dict[str, Any],
    state_path: str,
    shutdown_flag: list[bool],
    log_dir: str | None = None,
    working_dir: str | None = None,
    repo_map: str | None = None,
) -> None:
    """Run the main execution loop until all tasks complete or fail."""
    context = ToolContext(initial_cwd=working_dir)
    logger = RequestLogger(log_dir) if log_dir else None

    console.print(f"[dim]Working directory: {context.cwd}[/dim]")
    if log_dir:
        console.print(f"[dim]Logging requests to {log_dir}/[/dim]")
    if repo_map:
        console.print(f"[dim]Repo map enabled ({len(repo_map)} chars)[/dim]")

    state["status"] = "running"
    save_state(state, state_path)

    while not shutdown_flag[0]:
        task = select_next_task(state)

        if task is None:
            # No more tasks to run
            break

        execute_task(task, state, context, state_path, shutdown_flag, logger, repo_map)
        save_state(state, state_path)

        # Clean up any lingering processes between tasks to prevent port conflicts
        cleanup_spawned_processes()

    # Determine final status
    completed = sum(1 for t in state["tasks"] if t["status"] == "completed")
    failed = sum(1 for t in state["tasks"] if t["status"] == "failed")
    skipped = sum(1 for t in state["tasks"] if t["status"] == "skipped")
    pending = sum(1 for t in state["tasks"] if t["status"] == "pending")

    if shutdown_flag[0]:
        state["status"] = "paused"
    elif pending > 0:
        state["status"] = "blocked"
    elif failed > 0:
        state["status"] = "partial"
    else:
        state["status"] = "completed"

    save_state(state, state_path)

    console.print("\n[bold]Execution Summary:[/bold]")
    console.print(f"  Completed: {completed}")
    console.print(f"  Failed: {failed}")
    console.print(f"  Skipped: {skipped}")
    console.print(f"  Pending: {pending}")
