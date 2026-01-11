"""Error summarization for Ralph Task Runner."""

from anthropic import Anthropic

MODEL = "claude-opus-4-20250514"

SUMMARIZER_SYSTEM_PROMPT = """You are a technical error analyst. Your job is to summarize command failures into actionable lessons.

Given a failed command and its error output, provide a ONE SENTENCE summary that:
1. Identifies the root cause
2. Suggests what should be done differently

Be specific and technical. Examples:
- "Python command not found, use python3 instead"
- "Permission denied on /etc/hosts, need sudo"
- "Package 'foo' not found, check package name spelling or use different package manager"
- "Directory does not exist, create it first with mkdir -p"

Return ONLY the one-sentence lesson, nothing else."""


def summarize_error(
    command: str,
    stdout: str,
    stderr: str,
    exit_code: int,
    client: Anthropic,
) -> str:
    """Summarize a command failure into a lesson.

    Args:
        command: The command that failed
        stdout: Standard output from the command
        stderr: Standard error from the command
        exit_code: Exit code from the command
        client: Anthropic client instance

    Returns:
        A one-sentence lesson about the failure
    """
    # Combine output for context
    output = ""
    if stdout:
        output += f"STDOUT:\n{stdout}\n"
    if stderr:
        output += f"STDERR:\n{stderr}\n"
    if not output:
        output = "(no output)"

    prompt = f"""A command failed.

COMMAND: {command}
EXIT CODE: {exit_code}
OUTPUT:
{output}

Summarize the technical root cause in one sentence so the next attempt avoids this mistake."""

    response = client.messages.create(
        model=MODEL,
        max_tokens=150,
        system=SUMMARIZER_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": prompt}],
    )

    # Extract text
    for block in response.content:
        if hasattr(block, "text"):
            return block.text.strip()

    return "Unknown error occurred"
