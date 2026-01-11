"""Task planning using Claude API."""

import json
import re
from typing import Any

from anthropic import Anthropic

MODEL = "claude-opus-4-20250514"

PLANNER_SYSTEM_PROMPT = """You are a Technical Architect. Your job is to break down a coding objective into atomic, testable steps.

Rules:
1. Each step must be achievable with 1-5 shell commands or file writes
2. Steps must be verifiable - you should be able to confirm success
3. Identify dependencies explicitly - which tasks must complete before others can start
4. Independent tasks should have empty dependencies arrays
5. Order tasks logically, with setup tasks first
6. Each task needs a clear, actionable title and description
7. Assign a difficulty level to each task based on complexity:
   - "junior": Simple tasks like creating directories, basic file operations, running simple commands
   - "competent": Moderate tasks like writing code files, configuration, testing
   - "master": Complex tasks requiring debugging, architecture decisions, or intricate logic

IMPORTANT - Keep task count LOW (aim for 4-7 tasks total):
- CONSOLIDATE related work into single tasks (e.g., "Create server with health endpoint" not 3 separate tasks)
- CONSOLIDATE all testing into ONE task (e.g., "Test server: startup, endpoints, and static files")
- Do NOT create separate tasks for testing each endpoint - combine them
- Server testing should start the server ONCE, run ALL tests, then stop it

Return ONLY valid JSON with this exact structure:
{
  "tasks": [
    {
      "id": 1,
      "title": "Short action title",
      "description": "Detailed description of what to do and how to verify success",
      "dependencies": [],
      "difficulty": "junior"
    },
    {
      "id": 2,
      "title": "Another task",
      "description": "Description",
      "dependencies": [1],
      "difficulty": "competent"
    }
  ]
}

Important:
- Task IDs must be sequential integers starting at 1
- Dependencies reference task IDs that must complete first
- Include verification in descriptions (e.g., "Create X and verify with ls")
- Always include a difficulty level: "junior", "competent", or "master"
- Fewer, bigger tasks are better than many small tasks"""


def extract_json(text: str) -> dict[str, Any] | None:
    """Extract JSON from text that may contain markdown code blocks."""
    # Try to find JSON in code blocks first
    code_block_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", text, re.DOTALL)
    if code_block_match:
        text = code_block_match.group(1)

    # Try to parse as JSON
    try:
        return json.loads(text.strip())
    except json.JSONDecodeError:
        # Try to find JSON object in the text
        json_match = re.search(r"\{.*\}", text, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group())
            except json.JSONDecodeError:
                pass
    return None


def validate_tasks(data: dict[str, Any]) -> tuple[bool, str]:
    """Validate the task structure."""
    if "tasks" not in data:
        return False, "Missing 'tasks' key"

    tasks = data["tasks"]
    if not isinstance(tasks, list):
        return False, "'tasks' must be a list"

    if len(tasks) == 0:
        return False, "No tasks generated"

    task_ids = set()
    for task in tasks:
        # Check required fields
        for field in ["id", "title", "description"]:
            if field not in task:
                return False, f"Task missing required field: {field}"

        # Check ID uniqueness
        if task["id"] in task_ids:
            return False, f"Duplicate task ID: {task['id']}"
        task_ids.add(task["id"])

        # Check dependencies reference valid IDs
        for dep in task.get("dependencies", []):
            if dep not in task_ids and dep >= task["id"]:
                # Dependencies should reference earlier tasks
                pass  # We'll check after all tasks are processed

    # Verify all dependencies exist
    for task in tasks:
        for dep in task.get("dependencies", []):
            if dep not in task_ids:
                return False, f"Task {task['id']} has invalid dependency: {dep}"

    return True, "Valid"


def generate_plan(instructions: str, client: Anthropic) -> dict[str, Any]:
    """Generate a task plan from instructions using Claude.

    Args:
        instructions: The user's goal/instructions
        client: Anthropic client instance

    Returns:
        Dictionary with tasks list

    Raises:
        ValueError: If plan generation fails
    """
    response = client.messages.create(
        model=MODEL,
        max_tokens=4096,
        system=PLANNER_SYSTEM_PROMPT,
        messages=[
            {
                "role": "user",
                "content": f"Break down this objective into atomic tasks:\n\n{instructions}",
            }
        ],
    )

    # Extract text content
    text = ""
    for block in response.content:
        if hasattr(block, "text"):
            text += block.text

    # Parse JSON
    data = extract_json(text)
    if data is None:
        raise ValueError(f"Failed to parse JSON from response:\n{text[:500]}")

    # Validate structure
    valid, message = validate_tasks(data)
    if not valid:
        raise ValueError(f"Invalid task structure: {message}")

    # Add default fields to tasks
    for task in data["tasks"]:
        task.setdefault("status", "pending")
        task.setdefault("dependencies", [])
        task.setdefault("attempts", 0)
        task.setdefault("history", [])
        task.setdefault("difficulty", "competent")  # Default to competent if not specified
        # Validate difficulty is one of the allowed values
        if task["difficulty"] not in ("junior", "competent", "master"):
            task["difficulty"] = "competent"

    return data
