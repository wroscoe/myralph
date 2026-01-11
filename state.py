"""Simple state management for Ralph."""

import json
from dataclasses import dataclass, asdict, field
from pathlib import Path
from datetime import datetime


@dataclass
class RalphState:
    """Tracks Ralph's progress through planning, execution, and testing."""

    instructions: str
    phase: str = "planning"  # planning, executing, testing, done, failed
    plan: str = ""
    execution_summary: str = ""
    session_id: str | None = None
    started_at: str = field(default_factory=lambda: datetime.now().isoformat())
    model_used: str = "sonnet"  # sonnet or opus (after escalation)
    error: str | None = None

    def save(self, path: Path) -> None:
        """Save state to JSON file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2))

    @classmethod
    def load(cls, path: Path) -> "RalphState | None":
        """Load state from JSON file."""
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text())
            return cls(**data)
        except (json.JSONDecodeError, TypeError):
            return None

    def is_complete(self) -> bool:
        """Check if all phases are done."""
        return self.phase in ("done", "failed")
