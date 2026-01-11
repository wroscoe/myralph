# Ralph Conversion: Complete

## Summary

Ralph has been converted from a custom implementation (~1500 lines) to use the Claude Agent SDK (~150 lines).

## What Changed

### Before
```
executor.py    (850 lines)  - Manual agentic loop, tool execution
tools.py       (580 lines)  - Custom bash, file I/O, background processes
planner.py     (180 lines)  - Task DAG generation
aider_loop.py  (300 lines)  - Aider wrapper (unused)
orchestrator.py (170 lines) - Aider orchestration (unused)
summarizer.py  (70 lines)   - Error summarization
repomap.py     (270 lines)  - Codebase mapping
state.py       (120 lines)  - Complex state management
main.py        (650 lines)  - CLI with many commands
─────────────────────────────
Total: ~3200 lines across 9 files
```

### After
```
main.py        (380 lines)  - CLI + three-phase workflow
state.py       (40 lines)   - Simple dataclass
─────────────────────────────
Total: ~420 lines across 2 files
```

**88% reduction in code**

## New Architecture

```
┌─────────────────────────────────────────┐
│            instructions.md              │
└────────────────┬────────────────────────┘
                 │
                 ▼
┌─────────────────────────────────────────┐
│  Phase 1: PLANNING                      │
│  Agent SDK → Creates numbered plan      │
│  Model: Sonnet (escalate to Opus)       │
└────────────────┬────────────────────────┘
                 │
                 ▼
┌─────────────────────────────────────────┐
│  Phase 2: EXECUTION                     │
│  Agent SDK → Runs plan with tools       │
│  Tools: Read, Write, Edit, Bash, Glob   │
│  Model: Sonnet (escalate to Opus)       │
└────────────────┬────────────────────────┘
                 │
                 ▼
┌─────────────────────────────────────────┐
│  Phase 3: TESTING                       │
│  Agent SDK → Verifies work              │
│  Runs tests, checks files               │
│  Model: Sonnet (escalate to Opus)       │
└────────────────┬────────────────────────┘
                 │
                 ▼
              ✅ Done
```

## Model Escalation

1. Each phase starts with **Sonnet**
2. If stuck (detects "I cannot", errors, etc.) → **Opus**
3. If still stuck → Fail with report

## Commands

```bash
# Run on instructions file
python main.py run instructions.md

# Resume interrupted run
python main.py run --resume

# Check status
python main.py status

# List all runs
python main.py runs
```

## State Persistence

State saved to `.ralph/run_XXXX/state.json`:
- `phase`: planning | executing | testing | done | failed
- `plan`: The generated plan
- `model_used`: sonnet | opus
- `instructions`: Original task

Resume with `--resume` flag.

## SDK Features Used

| Feature | Usage |
|---------|-------|
| `query()` | Run each phase |
| `ClaudeAgentOptions.model` | Model selection |
| `ClaudeAgentOptions.allowed_tools` | Read, Write, Edit, Bash, Glob, Grep |
| `ClaudeAgentOptions.permission_mode` | "acceptEdits" for auto-approval |
| `ClaudeAgentOptions.cwd` | Working directory |
| `ResultMessage` | Final result and error detection |
| `AssistantMessage` | Stream output to console |

## Files

| File | Purpose |
|------|---------|
| `main.py` | CLI and three-phase workflow |
| `state.py` | Simple state dataclass |
| `requirements.txt` | Dependencies |
| `legacy/` | Old implementation (backup) |

## Installation

```bash
# Install Claude Code runtime
curl -fsSL https://claude.ai/install.sh | bash

# Install dependencies
pip install -r requirements.txt
```

## What's NOT Included

Removed features (available in legacy/ if needed):
- Complex task DAG with dependencies
- Background process management
- Custom repo mapping
- Per-task retries with learning
- Detailed cost tracking
- Request logging

These can be added back using SDK hooks if needed.
