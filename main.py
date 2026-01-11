#!/usr/bin/env python3
"""Ralph - Autonomous coding agent powered by Claude Agent SDK.

A simple three-phase workflow:
1. Plan - Create a step-by-step plan
2. Execute - Run the plan with verification
3. Test - Verify everything works
"""

import asyncio
import json
from dataclasses import dataclass, asdict, field
from datetime import datetime
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from claude_agent_sdk import query, ClaudeAgentOptions, ResultMessage, AssistantMessage, TextBlock
from state import RalphState

app = typer.Typer(name="ralph", help="Autonomous coding agent", add_completion=False)
console = Console()


@dataclass
class QueryLog:
    """Log entry for a single query."""
    timestamp: str
    phase: str
    model: str
    prompt_preview: str  # First 200 chars
    duration_ms: int = 0
    num_turns: int = 0
    cost_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    is_error: bool = False
    escalated: bool = False


class RequestLogger:
    """Logs queries to a JSON file."""

    def __init__(self, log_path: Path):
        self.log_path = log_path
        self.logs: list[dict] = []
        self._load()

    def _load(self):
        """Load existing logs."""
        if self.log_path.exists():
            try:
                self.logs = json.loads(self.log_path.read_text())
            except json.JSONDecodeError:
                self.logs = []

    def add(self, log: QueryLog):
        """Add a log entry and save."""
        self.logs.append(asdict(log))
        self.log_path.write_text(json.dumps(self.logs, indent=2))

    def total_cost(self) -> float:
        """Get total cost across all queries."""
        return sum(log.get("cost_usd", 0) for log in self.logs)

    def total_tokens(self) -> tuple[int, int]:
        """Get total (input, output) tokens."""
        input_tokens = sum(log.get("input_tokens", 0) for log in self.logs)
        output_tokens = sum(log.get("output_tokens", 0) for log in self.logs)
        return input_tokens, output_tokens


class TranscriptLogger:
    """Saves full request/response transcripts."""

    def __init__(self, transcript_path: Path):
        self.transcript_path = transcript_path
        self.transcripts: list[dict] = []
        self._load()

    def _load(self):
        """Load existing transcripts."""
        if self.transcript_path.exists():
            try:
                self.transcripts = json.loads(self.transcript_path.read_text())
            except json.JSONDecodeError:
                self.transcripts = []

    def start_query(self, phase: str, model: str, prompt: str) -> int:
        """Start a new query transcript. Returns query index."""
        entry = {
            "timestamp": datetime.now().isoformat(),
            "phase": phase,
            "model": model,
            "prompt": prompt,
            "messages": [],
            "result": None,
        }
        self.transcripts.append(entry)
        self._save()
        return len(self.transcripts) - 1

    def add_message(self, query_idx: int, message: dict):
        """Add a message to a query transcript."""
        if 0 <= query_idx < len(self.transcripts):
            self.transcripts[query_idx]["messages"].append(message)
            self._save()

    def set_result(self, query_idx: int, result: dict):
        """Set the final result for a query."""
        if 0 <= query_idx < len(self.transcripts):
            self.transcripts[query_idx]["result"] = result
            self._save()

    def _save(self):
        """Save transcripts to file."""
        self.transcript_path.write_text(json.dumps(self.transcripts, indent=2))


def message_to_dict(message) -> dict:
    """Convert SDK message to serializable dict."""
    from claude_agent_sdk import (
        UserMessage, AssistantMessage, SystemMessage, ResultMessage,
        TextBlock, ToolUseBlock, ToolResultBlock, ThinkingBlock
    )

    if isinstance(message, AssistantMessage):
        content = []
        for block in message.content:
            if isinstance(block, TextBlock):
                content.append({"type": "text", "text": block.text})
            elif isinstance(block, ToolUseBlock):
                content.append({"type": "tool_use", "name": block.name, "input": block.input})
            elif isinstance(block, ToolResultBlock):
                content.append({"type": "tool_result", "tool_use_id": block.tool_use_id, "content": str(block.content)[:500]})
            elif isinstance(block, ThinkingBlock):
                content.append({"type": "thinking", "thinking": block.thinking[:500]})
        return {"type": "assistant", "model": getattr(message, 'model', ''), "content": content}

    elif isinstance(message, UserMessage):
        # Handle tool results
        content = []
        for block in message.content:
            if isinstance(block, TextBlock):
                content.append({"type": "text", "text": block.text[:500]})
            elif isinstance(block, ToolResultBlock):
                content.append({
                    "type": "tool_result",
                    "tool_use_id": block.tool_use_id,
                    "content": str(block.content)[:500],
                    "is_error": getattr(block, 'is_error', None),
                })
        return {"type": "user", "content": content}

    elif isinstance(message, SystemMessage):
        return {"type": "system", "subtype": message.subtype, "data": message.data}

    elif isinstance(message, ResultMessage):
        usage = getattr(message, 'usage', {}) or {}
        return {
            "type": "result",
            "subtype": message.subtype,
            "is_error": message.is_error,
            "duration_ms": message.duration_ms,
            "num_turns": message.num_turns,
            "cost_usd": getattr(message, 'total_cost_usd', None),
            "input_tokens": usage.get('input_tokens', 0),
            "output_tokens": usage.get('output_tokens', 0),
            "result": getattr(message, 'result', None),
        }

    return {"type": "unknown", "repr": repr(message)[:200]}


# Global loggers, set per run
_logger: RequestLogger | None = None
_transcript: TranscriptLogger | None = None


def set_logger(logger: RequestLogger):
    global _logger
    _logger = logger


def get_logger() -> RequestLogger | None:
    return _logger


def set_transcript(transcript: TranscriptLogger):
    global _transcript
    _transcript = transcript


def get_transcript() -> TranscriptLogger | None:
    return _transcript

MODELS = {
    "sonnet": "claude-sonnet-4-20250514",
    "opus": "claude-opus-4-20250514",
    "haiku": "claude-3-5-haiku-20241022",  # No Haiku 4 yet, use 3.5
}

# Defaults
DEFAULT_MODEL = "sonnet"
ESCALATION_MODEL = "opus"

RUNS_DIR = ".ralph"
DEFAULT_INSTRUCTIONS = "instructions.md"

# Marker the agent outputs when task is complete
SUCCESS_MARKER = "[TASK_COMPLETE]"
FAILURE_MARKER = "[TASK_FAILED]"


def detect_success(text: str) -> bool | None:
    """Check if output contains success/failure marker.

    Returns: True if success, False if failure, None if no marker found.
    """
    if SUCCESS_MARKER in text:
        return True
    if FAILURE_MARKER in text:
        return False
    return None


async def run_agent(
    prompt: str,
    model: str = "",
    cwd: Path | None = None,
    phase: str = "",
    escalated: bool = False,
) -> tuple[bool, str, str | None]:
    """Run agent with given prompt.

    Returns: (success, result_text, session_id)
    """
    # Default to sonnet if no model specified
    if not model:
        model = MODELS[DEFAULT_MODEL]

    options = ClaudeAgentOptions(
        model=model,
        allowed_tools=[
            "Read", "Write", "Edit", "Bash", "Glob", "Grep",
            "Task", "TaskOutput", "WebSearch", "WebFetch", "KillShell",
        ],
        disallowed_tools=["EnterPlanMode", "ExitPlanMode", "AskUserQuestion", "TodoWrite"],
        permission_mode="acceptEdits",
        cwd=str(cwd) if cwd else None,
        system_prompt=f"""You are an autonomous coding agent. Complete tasks directly without asking questions or entering plan mode. Just do the work.

IMPORTANT - Context efficiency:
- Do NOT re-read files you've already read or just edited. Trust your memory.
- After using Edit, the new content is returned - no need to Read again.
- Use offset/limit params for large files instead of reading everything.
- Avoid reading the same reference files multiple times.

When finished, output {SUCCESS_MARKER} on its own line. If you cannot complete the task, output {FAILURE_MARKER} instead.""",
    )

    all_text = []  # Accumulate all assistant text
    result_text = ""
    session_id = None
    is_error = False

    # For logging
    duration_ms = 0
    num_turns = 0
    cost_usd = 0.0
    input_tokens = 0
    output_tokens = 0

    # Start transcript
    transcript = get_transcript()
    query_idx = -1
    if transcript:
        query_idx = transcript.start_query(phase, model, prompt)

    try:
        async for message in query(prompt=prompt, options=options):
            # Log to transcript
            if transcript and query_idx >= 0:
                transcript.add_message(query_idx, message_to_dict(message))

            # Extract session ID from init message
            if hasattr(message, 'subtype') and message.subtype == 'init':
                session_id = getattr(message, 'session_id', None)

            # Capture assistant text for display and analysis
            if isinstance(message, AssistantMessage):
                for block in message.content:
                    if isinstance(block, TextBlock):
                        console.print(f"[dim]{block.text}[/dim]")
                        all_text.append(block.text)

            # Capture final result and usage info
            if isinstance(message, ResultMessage):
                result_text = getattr(message, 'result', '') or ''
                is_error = message.is_error
                duration_ms = getattr(message, 'duration_ms', 0)
                num_turns = getattr(message, 'num_turns', 0)
                cost_usd = getattr(message, 'total_cost_usd', 0.0) or 0.0

                # Extract token usage
                usage = getattr(message, 'usage', {}) or {}
                input_tokens = usage.get('input_tokens', 0)
                output_tokens = usage.get('output_tokens', 0)

        # Log this query
        logger = get_logger()
        if logger:
            log_entry = QueryLog(
                timestamp=datetime.now().isoformat(),
                phase=phase,
                model=model.split("-")[1] if "-" in model else model,  # "sonnet" or "opus"
                prompt_preview=prompt[:200].replace("\n", " "),
                duration_ms=duration_ms,
                num_turns=num_turns,
                cost_usd=cost_usd,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                is_error=is_error,
                escalated=escalated,
            )
            logger.add(log_entry)
            console.print(f"[dim]Cost: ${cost_usd:.4f} | Tokens: {input_tokens:,} in / {output_tokens:,} out[/dim]")

        # Combine all text for analysis
        full_output = "\n".join(all_text) + "\n" + result_text

        # Check for explicit success/failure markers
        success = detect_success(full_output)
        if success is not None:
            return success, result_text, session_id

        # No marker found - treat SDK error as failure, otherwise assume success
        return not is_error, result_text, session_id

    except Exception as e:
        console.print(f"[red]Agent error: {e}[/red]")
        # Check if task completed before the error
        full_output = "\n".join(all_text) + "\n" + result_text
        success = detect_success(full_output)
        if success:
            console.print("[green]Task completed before error - treating as success[/green]")
            return True, result_text, session_id
        return False, f"Error: {e}", None


async def run_with_escalation(
    prompt: str,
    cwd: Path | None = None,
    phase: str = "",
    primary_model: str = DEFAULT_MODEL,
    escalation_model: str = ESCALATION_MODEL,
) -> tuple[str, str]:
    """Run with primary model, escalate to escalation model if stuck.

    Returns: (result_text, model_used)
    """
    primary_full = MODELS.get(primary_model, MODELS[DEFAULT_MODEL])
    escalation_full = MODELS.get(escalation_model, MODELS[ESCALATION_MODEL])

    console.print(f"\n[bold cyan]Starting {phase} with {primary_model}...[/bold cyan]")

    success, result, session_id = await run_agent(prompt, primary_full, cwd, phase=phase, escalated=False)

    if not success and primary_model != escalation_model:
        console.print(f"[yellow]{primary_model} got stuck, escalating to {escalation_model}...[/yellow]")
        success, result, session_id = await run_agent(prompt, escalation_full, cwd, phase=phase, escalated=True)
        return result, escalation_model

    return result, primary_model


async def ralph_run(
    instructions: str,
    work_dir: Path,
    state_path: Path,
    primary_model: str = DEFAULT_MODEL,
    escalation_model: str = ESCALATION_MODEL,
) -> bool:
    """Main Ralph workflow: Plan -> Execute -> Test."""

    # Load or create state
    state = RalphState.load(state_path)
    if state is None:
        state = RalphState(instructions=instructions)
        state.save(state_path)
        console.print(f"[green]Created new run[/green]")
    else:
        console.print(f"[blue]Resuming from phase: {state.phase}[/blue]")

    # Phase 1: Planning
    if state.phase == "planning":
        console.print("\n[bold]Phase 1: Planning[/bold]")

        plan, model = await run_with_escalation(
            prompt=f"""Create a concise plan to accomplish this task.
Return 3-5 high-level steps maximum. Each step can include multiple sub-actions.
Focus on the major milestones, not every small edit.

Task:
{instructions}
""",
            cwd=work_dir,
            phase="planning",
            primary_model=primary_model,
            escalation_model=escalation_model,
        )

        state.plan = plan
        state.phase = "executing"
        state.model_used = model
        state.save(state_path)

        console.print("\n[green]Plan created:[/green]")
        console.print(plan)

    # Phase 2: Execution
    if state.phase == "executing":
        console.print("\n[bold]Phase 2: Execution[/bold]")

        result, model = await run_with_escalation(
            prompt=f"""Execute this plan step by step.
After completing each step, verify it worked before moving on.
If something fails, try to fix it before continuing.

When done, output a summary section like this:
## EXECUTION SUMMARY
- Files created: [list files]
- Files modified: [list files]
- Commands run: [key commands]
- Issues encountered: [any problems and how resolved]

Plan:
{state.plan}

Original task:
{instructions}
""",
            cwd=work_dir,
            phase="execution",
            primary_model=primary_model,
            escalation_model=escalation_model,
        )

        state.execution_summary = result
        state.phase = "testing"
        state.model_used = model
        state.save(state_path)

        console.print("\n[green]Execution complete[/green]")

    # Phase 3: Testing
    if state.phase == "testing":
        console.print("\n[bold]Phase 3: Testing[/bold]")

        execution_summary = getattr(state, 'execution_summary', '') or 'No summary available'

        result, model = await run_with_escalation(
            prompt=f"""Verify the work is complete and working:

1. Run any existing tests (pytest, npm test, go test, etc.)
2. If no tests exist, manually verify the task requirements are met
3. Check that all files were created/modified correctly
4. Report what passed and what failed

Original task:
{instructions}

What was implemented:
{execution_summary}
""",
            cwd=work_dir,
            phase="testing",
            primary_model=primary_model,
            escalation_model=escalation_model,
        )

        state.phase = "done"
        state.model_used = model
        state.save(state_path)

        console.print("\n[green]Testing complete[/green]")
        console.print(result)

    return state.phase == "done"


def get_next_run_dir(base_path: Path) -> Path:
    """Get the next available run directory."""
    ralph_dir = base_path / RUNS_DIR
    ralph_dir.mkdir(exist_ok=True)

    existing = [d for d in ralph_dir.iterdir() if d.is_dir() and d.name.startswith("run_")]

    if existing:
        numbers = []
        for d in existing:
            try:
                numbers.append(int(d.name.split("_")[1]))
            except (IndexError, ValueError):
                pass
        next_num = max(numbers) + 1 if numbers else 1
    else:
        next_num = 1

    return ralph_dir / f"run_{next_num:04d}"


def get_latest_run_dir(base_path: Path) -> Path | None:
    """Get the most recent run directory."""
    ralph_dir = base_path / RUNS_DIR
    if not ralph_dir.exists():
        return None

    existing = [d for d in ralph_dir.iterdir() if d.is_dir() and d.name.startswith("run_")]
    if not existing:
        return None

    def get_num(d: Path) -> int:
        try:
            return int(d.name.split("_")[1])
        except (IndexError, ValueError):
            return 0

    return max(existing, key=get_num)


@app.command()
def run(
    instructions: Path = typer.Argument(
        None,
        help="Path to instructions file",
    ),
    prompt: str = typer.Option(
        None,
        "--prompt", "-p",
        help="One-off prompt (alternative to instructions file)",
    ),
    resume: bool = typer.Option(
        False,
        "--resume", "-r",
        help="Resume the latest run",
    ),
    model: str = typer.Option(
        DEFAULT_MODEL,
        "--model", "-m",
        help="Primary model to use (sonnet, opus, haiku)",
    ),
    escalate_to: str = typer.Option(
        ESCALATION_MODEL,
        "--escalate-to", "-e",
        help="Model to escalate to if stuck (sonnet, opus, haiku)",
    ),
) -> None:
    """Run Ralph on an instructions file or one-off prompt."""
    # Validate model names
    if model not in MODELS:
        console.print(f"[red]Invalid model: {model}. Choose from: {', '.join(MODELS.keys())}[/red]")
        raise typer.Exit(1)
    if escalate_to not in MODELS:
        console.print(f"[red]Invalid escalation model: {escalate_to}. Choose from: {', '.join(MODELS.keys())}[/red]")
        raise typer.Exit(1)

    # Must have either instructions file, prompt, or resume
    if not resume and not prompt and not instructions:
        console.print("[red]Provide an instructions file, --prompt, or --resume[/red]")
        raise typer.Exit(1)

    # Determine project root
    project_root = Path.cwd()
    if instructions and instructions.parent != Path("."):
        project_root = instructions.parent.resolve()

    # Determine run directory
    if resume:
        run_dir = get_latest_run_dir(project_root)
        if not run_dir:
            console.print("[red]No previous run found to resume[/red]")
            raise typer.Exit(1)
    else:
        run_dir = get_next_run_dir(project_root)

    run_dir.mkdir(parents=True, exist_ok=True)
    state_path = run_dir / "state.json"
    log_path = run_dir / "queries.json"
    transcript_path = run_dir / "transcript.json"

    # Initialize loggers
    logger = RequestLogger(log_path)
    set_logger(logger)

    transcript = TranscriptLogger(transcript_path)
    set_transcript(transcript)

    console.print(f"[bold cyan]Run directory: {run_dir}[/bold cyan]")

    # Read instructions
    if not resume:
        if prompt:
            # Use one-off prompt
            instructions_text = prompt
        elif instructions and instructions.exists():
            # Use instructions file
            instructions_text = instructions.read_text()
        else:
            console.print(f"[red]Instructions file not found: {instructions}[/red]")
            raise typer.Exit(1)
        # Copy instructions to run directory
        (run_dir / "instructions.md").write_text(instructions_text)
    else:
        # Load from run directory
        saved_instructions = run_dir / "instructions.md"
        if saved_instructions.exists():
            instructions_text = saved_instructions.read_text()
        else:
            state = RalphState.load(state_path)
            if state:
                instructions_text = state.instructions
            else:
                console.print("[red]Cannot find instructions for resume[/red]")
                raise typer.Exit(1)

    console.print(f"[dim]Model: {model} (escalate to {escalate_to})[/dim]")

    # Run the workflow
    try:
        success = asyncio.run(ralph_run(
            instructions_text,
            project_root,
            state_path,
            primary_model=model,
            escalation_model=escalate_to,
        ))

        if success:
            console.print("\n[bold green]All phases completed successfully![/bold green]")
        else:
            console.print("\n[bold yellow]Completed with issues[/bold yellow]")

        # Print cost summary
        total_cost = logger.total_cost()
        input_tokens, output_tokens = logger.total_tokens()
        console.print(f"\n[bold]Total cost: ${total_cost:.4f}[/bold]")
        console.print(f"[dim]Tokens: {input_tokens:,} in / {output_tokens:,} out[/dim]")
        console.print(f"[dim]Cost summary: {log_path}[/dim]")
        console.print(f"[dim]Full transcript: {transcript_path}[/dim]")

    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted. Use --resume to continue.[/yellow]")
        raise typer.Exit(130)


@app.command()
def status(
    project_path: Path = typer.Argument(".", help="Path to project directory"),
) -> None:
    """Show current status."""
    project_path = project_path.resolve()
    run_dir = get_latest_run_dir(project_path)

    if not run_dir:
        console.print("[yellow]No runs found[/yellow]")
        return

    state_path = run_dir / "state.json"
    state = RalphState.load(state_path)

    if not state:
        console.print(f"[yellow]No state found in {run_dir}[/yellow]")
        return

    console.print(f"\n[bold cyan]Run: {run_dir.name}[/bold cyan]")
    console.print(f"Phase: {state.phase}")
    console.print(f"Model: {state.model_used}")
    console.print(f"Started: {state.started_at}")

    if state.plan:
        console.print(f"\n[bold]Plan:[/bold]")
        console.print(state.plan[:500] + "..." if len(state.plan) > 500 else state.plan)


@app.command()
def runs(
    project_path: Path = typer.Argument(".", help="Path to project directory"),
) -> None:
    """List all runs."""
    project_path = project_path.resolve()
    ralph_dir = project_path / RUNS_DIR

    if not ralph_dir.exists():
        console.print("[yellow]No runs found[/yellow]")
        return

    run_dirs = sorted(
        [d for d in ralph_dir.iterdir() if d.is_dir() and d.name.startswith("run_")],
        key=lambda d: d.name,
    )

    if not run_dirs:
        console.print("[yellow]No runs found[/yellow]")
        return

    for run_dir in run_dirs:
        state = RalphState.load(run_dir / "state.json")
        if state:
            phase_color = {
                "done": "green",
                "failed": "red",
                "planning": "blue",
                "executing": "yellow",
                "testing": "cyan",
            }.get(state.phase, "white")
            console.print(f"{run_dir.name}: [{phase_color}]{state.phase}[/{phase_color}] ({state.model_used})")
        else:
            console.print(f"{run_dir.name}: [dim]no state[/dim]")


@app.command()
def costs(
    project_path: Path = typer.Argument(".", help="Path to project directory"),
    run_num: int = typer.Option(None, "--run", "-n", help="Specific run number"),
) -> None:
    """Show cost breakdown for a run."""
    project_path = project_path.resolve()
    ralph_dir = project_path / RUNS_DIR

    if run_num:
        run_dir = ralph_dir / f"run_{run_num:04d}"
    else:
        run_dir = get_latest_run_dir(project_path)

    if not run_dir or not run_dir.exists():
        console.print("[yellow]No runs found[/yellow]")
        return

    log_path = run_dir / "queries.json"
    if not log_path.exists():
        console.print(f"[yellow]No query logs found in {run_dir}[/yellow]")
        return

    logger = RequestLogger(log_path)

    console.print(f"\n[bold cyan]Run: {run_dir.name}[/bold cyan]\n")

    # Create table
    table = Table(title="Query Costs")
    table.add_column("#", style="cyan", justify="right")
    table.add_column("Phase")
    table.add_column("Model")
    table.add_column("Turns", justify="right")
    table.add_column("Input", justify="right")
    table.add_column("Output", justify="right")
    table.add_column("Cost", justify="right", style="green")
    table.add_column("Escalated")

    for i, log in enumerate(logger.logs, 1):
        escalated = "Yes" if log.get("escalated") else ""
        table.add_row(
            str(i),
            log.get("phase", ""),
            log.get("model", ""),
            str(log.get("num_turns", 0)),
            f"{log.get('input_tokens', 0):,}",
            f"{log.get('output_tokens', 0):,}",
            f"${log.get('cost_usd', 0):.4f}",
            escalated,
        )

    console.print(table)

    # Summary
    total_cost = logger.total_cost()
    input_tokens, output_tokens = logger.total_tokens()
    console.print(f"\n[bold]Total: {len(logger.logs)} queries[/bold]")
    console.print(f"Tokens: {input_tokens:,} in / {output_tokens:,} out")
    console.print(f"[bold green]Total cost: ${total_cost:.4f}[/bold green]")


@app.command()
def transcript(
    project_path: Path = typer.Argument(".", help="Path to project directory"),
    run_num: int = typer.Option(None, "--run", "-n", help="Specific run number"),
    query_num: int = typer.Option(None, "--query", "-q", help="Specific query number"),
) -> None:
    """View full request/response transcript."""
    project_path = project_path.resolve()
    ralph_dir = project_path / RUNS_DIR

    if run_num:
        run_dir = ralph_dir / f"run_{run_num:04d}"
    else:
        run_dir = get_latest_run_dir(project_path)

    if not run_dir or not run_dir.exists():
        console.print("[yellow]No runs found[/yellow]")
        return

    transcript_path = run_dir / "transcript.json"
    if not transcript_path.exists():
        console.print(f"[yellow]No transcript found in {run_dir}[/yellow]")
        return

    data = json.loads(transcript_path.read_text())

    console.print(f"\n[bold cyan]Run: {run_dir.name}[/bold cyan]")
    console.print(f"[dim]Total queries: {len(data)}[/dim]\n")

    if query_num is not None:
        # Show specific query
        if 1 <= query_num <= len(data):
            q = data[query_num - 1]
            console.print(f"[bold]Query {query_num}: {q['phase']}[/bold] ({q['model']})")
            console.print(f"[dim]Timestamp: {q['timestamp']}[/dim]\n")

            console.print("[bold cyan]Prompt:[/bold cyan]")
            console.print(q['prompt'])
            console.print()

            console.print("[bold cyan]Messages:[/bold cyan]")
            for i, msg in enumerate(q['messages'], 1):
                if msg['type'] == 'assistant':
                    console.print(f"\n[bold green]Assistant ({msg.get('model', '')}):[/bold green]")
                    for block in msg.get('content', []):
                        if block['type'] == 'text':
                            console.print(block['text'])
                        elif block['type'] == 'tool_use':
                            console.print(f"[yellow]Tool: {block['name']}[/yellow]")
                            console.print(f"[dim]{json.dumps(block['input'], indent=2)[:500]}[/dim]")
                elif msg['type'] == 'result':
                    console.print(f"\n[bold blue]Result:[/bold blue]")
                    console.print(f"Turns: {msg.get('num_turns')} | Cost: ${msg.get('cost_usd', 0):.4f}")
        else:
            console.print(f"[red]Query {query_num} not found (1-{len(data)} available)[/red]")
    else:
        # Show summary of all queries
        for i, q in enumerate(data, 1):
            msg_count = len(q.get('messages', []))
            result = q.get('result', {}) or {}
            cost = result.get('cost_usd', 0) or 0

            console.print(f"[bold]{i}. {q['phase']}[/bold] ({q['model']})")
            console.print(f"   Messages: {msg_count} | Cost: ${cost:.4f}")
            console.print(f"   [dim]{q['prompt'][:100]}...[/dim]\n")

        console.print(f"[dim]Use --query N to view full details of a query[/dim]")


@app.command()
def analyze(
    project_path: Path = typer.Argument(".", help="Path to project directory"),
    run_num: int = typer.Option(None, "--run", "-n", help="Specific run number"),
) -> None:
    """Analyze transcript for context optimization opportunities."""
    project_path = project_path.resolve()
    ralph_dir = project_path / RUNS_DIR

    if run_num:
        run_dir = ralph_dir / f"run_{run_num:04d}"
    else:
        run_dir = get_latest_run_dir(project_path)

    if not run_dir or not run_dir.exists():
        console.print("[yellow]No runs found[/yellow]")
        return

    transcript_path = run_dir / "transcript.json"
    if not transcript_path.exists():
        console.print(f"[yellow]No transcript found in {run_dir}[/yellow]")
        return

    data = json.loads(transcript_path.read_text())

    console.print(f"\n[bold cyan]Context Analysis: {run_dir.name}[/bold cyan]\n")

    # Analyze each query
    for q_idx, query in enumerate(data, 1):
        console.print(f"[bold]Query {q_idx}: {query['phase']}[/bold]")

        # Find large tool results
        large_items = []
        for msg in query.get('messages', []):
            if msg.get('type') == 'user':
                for block in msg.get('content', []):
                    if block.get('type') == 'tool_result':
                        content = block.get('content', '')
                        size = len(content)
                        if size > 200:  # Only show significant ones
                            # Estimate tokens (~4 chars per token)
                            est_tokens = size // 4
                            large_items.append({
                                'type': 'tool_result',
                                'size': size,
                                'tokens': est_tokens,
                                'preview': content[:100].replace('\n', ' '),
                            })
            elif msg.get('type') == 'assistant':
                for block in msg.get('content', []):
                    if block.get('type') == 'text':
                        text = block.get('text', '')
                        size = len(text)
                        if size > 500:
                            est_tokens = size // 4
                            large_items.append({
                                'type': 'assistant_text',
                                'size': size,
                                'tokens': est_tokens,
                                'preview': text[:100].replace('\n', ' '),
                            })

        # Sort by size and show top items
        large_items.sort(key=lambda x: x['size'], reverse=True)

        if large_items:
            total_tokens = sum(item['tokens'] for item in large_items)
            console.print(f"  [dim]Estimated context: ~{total_tokens:,} tokens[/dim]")

            for item in large_items[:5]:  # Top 5 largest
                type_color = "yellow" if item['type'] == 'tool_result' else "blue"
                console.print(f"  [{type_color}]{item['type']}[/{type_color}]: ~{item['tokens']:,} tokens")
                console.print(f"    [dim]{item['preview']}...[/dim]")
        else:
            console.print("  [dim]No large items[/dim]")

        console.print()

    # Summary recommendations
    console.print("[bold]Recommendations:[/bold]")
    console.print("  • Truncate large file reads (use limit parameter)")
    console.print("  • Summarize long command outputs")
    console.print("  • Consider fresh sessions between phases")


if __name__ == "__main__":
    app()
