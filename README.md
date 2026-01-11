# Ralph

A Python-based autonomous agent that executes complex coding tasks by breaking them down and iterating through failure.

## Philosophy

- **Fail Forward:** Errors are inputs for the next attempt, not stopping points
- **Stateful Persistence:** State is saved to disk; can be stopped and resumed
- **Dependency Awareness:** If one task is blocked, Ralph works on unrelated tasks

## Installation

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=your_key_here
```

## Usage

```bash
# Create instructions.md with your goal, then run:
python main.py run

# Resume the latest run:
python main.py run --resume

# Run with repo map for codebase navigation:
python main.py run --map

# List all runs:
python main.py runs

# Check status of latest run:
python main.py status

# Check status of specific run:
python main.py status --run 1

# Preview the plan without executing:
python main.py plan

# Generate a repo map:
python main.py map /path/to/repo

# Reset/delete the latest run:
python main.py reset -f
```

## Run Organization

Each run is stored in its own directory under `.ralph/`:

```
your-project/
├── instructions.md          # Your task instructions
├── .ralph/
│   ├── run_0001/
│   │   ├── state.json       # Task state and progress
│   │   ├── instructions.md  # Copy of instructions
│   │   ├── report.md        # Execution report
│   │   └── logs/            # Request/response logs
│   │       ├── request_0001.json
│   │       ├── request_0002.json
│   │       └── ...
│   └── run_0002/
│       └── ...
└── your-code/               # Your actual project files
```

This keeps Ralph's data separate from your project files.

## How It Works

1. **Planner** - Reads `instructions.md` and generates a task DAG
2. **Executor** - Runs tasks using the appropriate model based on difficulty:
   - `junior` tasks → Claude 3 Haiku ($0.25/$1.25 per 1M tokens)
   - `competent` tasks → Claude 3.5 Sonnet ($3/$15 per 1M tokens)
   - `master` tasks → Claude 3 Opus ($15/$75 per 1M tokens)
3. **Reporter** - Generates `report.md` on completion

## Commands

| Command | Description |
|---------|-------------|
| `run` | Start a new run or resume with `--resume` |
| `runs` | List all runs for a project |
| `status` | Show task status for a run |
| `reset` | Delete a run directory |
| `plan` | Preview generated tasks without running |
| `map` | Generate a repository map |

## Task Difficulty

Tasks are assigned difficulty levels that determine which model runs them:

- **junior**: Simple tasks (create directories, basic file ops)
- **competent**: Moderate tasks (write code, configuration)
- **master**: Complex tasks (debugging, architecture decisions)

## Tools Available to Agent

- `run_bash` - Execute shell commands (with timeout)
- `write_file` - Create/overwrite files
- `read_file` - Read file contents
- `task_complete` - Mark task as done

## Safety

- Dangerous commands are blocked (`rm -rf /`, `mkfs`, etc.)
- Tasks auto-fail after max retries
- Dependent tasks are skipped when a dependency fails
- Graceful shutdown on SIGINT (Ctrl+C)
