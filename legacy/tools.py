"""Tool implementations for Ralph Task Runner."""

import contextlib
import os
import re
import signal
import socket
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

# Maximum output characters to preserve context window
MAX_OUTPUT_CHARS = 2000

# Interactive commands that would hang
FORBIDDEN_COMMANDS = ["nano", "vim", "vi", "less", "more", "man", "emacs"]

# Dangerous commands that could harm the system
DANGEROUS_PATTERNS = [
    r"rm\s+(-[rf]+\s+)*\s*/\s*$",  # rm -rf /
    r"rm\s+(-[rf]+\s+)*\s*/\*",  # rm -rf /*
    r"mkfs",
    r":\(\)\{\s*:\|:&\s*\};:",  # fork bomb
    r"shutdown",
    r"reboot",
    r"init\s+[06]",
    r"dd\s+.*of=/dev/[sh]d",  # dd to disk devices
    r">\s*/dev/[sh]d",  # redirect to disk devices
]


@dataclass
class BashResult:
    """Result from running a bash command."""

    command: str
    stdout: str
    stderr: str
    exit_code: int
    timed_out: bool
    blocked: bool
    block_reason: str | None = None


@dataclass
class BackgroundProcess:
    """A background process with its output."""

    process_id: str
    command: str
    process: subprocess.Popen
    stdout_lines: list = field(default_factory=list)
    stderr_lines: list = field(default_factory=list)
    started_at: float = field(default_factory=time.time)
    port: Optional[int] = None  # Track port if this is a server

    def is_running(self) -> bool:
        return self.process.poll() is None

    def get_exit_code(self) -> Optional[int]:
        return self.process.poll()


def _extract_port_from_command(command: str) -> Optional[int]:
    """Try to extract port number from a server command."""
    # Look for common patterns like :8080, port=8080, PORT=8080, etc.
    patterns = [
        r':(\d{4,5})\b',           # :8080
        r'port[=\s]+(\d{4,5})',    # port=8080 or port 8080
        r'PORT[=\s]+(\d{4,5})',    # PORT=8080
        r'-p\s*(\d{4,5})',         # -p 8080
        r'--port[=\s]+(\d{4,5})',  # --port=8080
    ]
    for pattern in patterns:
        match = re.search(pattern, command, re.IGNORECASE)
        if match:
            return int(match.group(1))
    # Default assumption for Python http servers
    if 'server.py' in command or 'http.server' in command:
        return 8080
    return None


def _check_port_has_connections(port: int) -> bool:
    """Check if port has active ESTABLISHED connections."""
    try:
        result = subprocess.run(
            f"lsof -i :{port} 2>/dev/null | grep ESTABLISHED",
            shell=True,
            capture_output=True,
            text=True,
        )
        return bool(result.stdout.strip())
    except Exception:
        return False


def _wait_for_port_free(port: int, timeout: float = 5.0) -> bool:
    """Wait for a port to become free. Returns True if port is free."""
    start = time.time()
    while time.time() - start < timeout:
        result = subprocess.run(
            f"lsof -i :{port} 2>/dev/null",
            shell=True,
            capture_output=True,
        )
        if result.returncode != 0:  # No process using port
            return True
        time.sleep(0.5)
    return False


class BackgroundProcessManager:
    """Manages background processes started by Ralph."""

    def __init__(self):
        self._processes: dict[str, BackgroundProcess] = {}
        self._counter = 0
        self._lock = threading.Lock()

    def start(self, command: str, cwd: Path) -> tuple[str, str]:
        """Start a background process. Returns (process_id, message)."""
        with self._lock:
            self._counter += 1
            process_id = f"bg_{self._counter}"

        # Try to extract port from command for smart shutdown later
        port = _extract_port_from_command(command)

        try:
            process = subprocess.Popen(
                command,
                shell=True,
                cwd=str(cwd),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,  # Line buffered
            )

            bg_proc = BackgroundProcess(
                process_id=process_id,
                command=command,
                process=process,
                port=port,
            )

            # Start threads to capture output
            def read_stdout():
                for line in process.stdout:
                    bg_proc.stdout_lines.append(line.rstrip())

            def read_stderr():
                for line in process.stderr:
                    bg_proc.stderr_lines.append(line.rstrip())

            threading.Thread(target=read_stdout, daemon=True).start()
            threading.Thread(target=read_stderr, daemon=True).start()

            with self._lock:
                self._processes[process_id] = bg_proc

            return process_id, f"Started background process {process_id}: {command}"

        except Exception as e:
            return "", f"Failed to start background process: {e}"

    def read_output(self, process_id: str) -> tuple[bool, str]:
        """Read output from a background process."""
        with self._lock:
            if process_id not in self._processes:
                return False, f"No such background process: {process_id}"

            bg_proc = self._processes[process_id]

        # Give a moment for output to accumulate
        time.sleep(0.1)

        status = "running" if bg_proc.is_running() else f"exited ({bg_proc.get_exit_code()})"
        stdout = "\n".join(bg_proc.stdout_lines[-50:])  # Last 50 lines
        stderr = "\n".join(bg_proc.stderr_lines[-50:])

        result = f"Process {process_id} [{status}]\n"
        if stdout:
            result += f"STDOUT:\n{stdout}\n"
        if stderr:
            result += f"STDERR:\n{stderr}\n"
        if not stdout and not stderr:
            result += "(no output yet)\n"

        return True, result

    def kill(self, process_id: str) -> tuple[bool, str]:
        """Kill a background process with smart shutdown to avoid TIME_WAIT."""
        with self._lock:
            if process_id not in self._processes:
                return False, f"No such background process: {process_id}"

            bg_proc = self._processes[process_id]

        if not bg_proc.is_running():
            return True, f"Process {process_id} already exited with code {bg_proc.get_exit_code()}"

        port = bg_proc.port
        messages = []

        try:
            # Step 1: If we know the port, wait for connections to drain
            # This ensures the CLIENT closes first, avoiding TIME_WAIT on the server port
            if port:
                if _check_port_has_connections(port):
                    messages.append(f"Waiting for connections on port {port} to drain...")
                    time.sleep(2)  # Give clients time to close connections

            # Step 2: Terminate the server process gracefully
            bg_proc.process.terminate()
            try:
                bg_proc.process.wait(timeout=5)
                messages.append(f"Process {process_id} terminated")
            except subprocess.TimeoutExpired:
                bg_proc.process.kill()
                bg_proc.process.wait(timeout=2)
                messages.append(f"Process {process_id} force killed")

            # Step 3: Verify port is free (if we tracked it)
            if port:
                if _wait_for_port_free(port, timeout=3.0):
                    messages.append(f"Port {port} is free")
                else:
                    messages.append(f"Warning: Port {port} may be in TIME_WAIT. Consider using port {port + 1} for next server.")

            return True, " | ".join(messages)

        except Exception as e:
            return False, f"Failed to kill process: {e}"

    def list_processes(self) -> str:
        """List all background processes."""
        with self._lock:
            if not self._processes:
                return "No background processes running"

            lines = ["Background processes:"]
            for pid, bg_proc in self._processes.items():
                status = "running" if bg_proc.is_running() else f"exited ({bg_proc.get_exit_code()})"
                lines.append(f"  {pid}: {bg_proc.command[:50]}... [{status}]")
            return "\n".join(lines)

    def cleanup_all(self) -> None:
        """Kill all background processes with smart shutdown."""
        ports_to_check = []

        with self._lock:
            for bg_proc in self._processes.values():
                if bg_proc.port:
                    ports_to_check.append(bg_proc.port)
                if bg_proc.is_running():
                    try:
                        bg_proc.process.terminate()
                        bg_proc.process.wait(timeout=2)
                    except:
                        try:
                            bg_proc.process.kill()
                            bg_proc.process.wait(timeout=1)
                        except:
                            pass
            self._processes.clear()

        # Wait for ports to be released
        for port in ports_to_check:
            _wait_for_port_free(port, timeout=2.0)


# Global background process manager
_bg_manager = BackgroundProcessManager()


def get_background_manager() -> BackgroundProcessManager:
    """Get the global background process manager."""
    return _bg_manager


def check_output(process_id: str) -> tuple[bool, str]:
    """Check output from a background process.

    Args:
        process_id: The process_id returned from run_bash(background=True)

    Returns:
        Tuple of (success, output_text)
    """
    return _bg_manager.read_output(process_id)


def get_free_port(start_port: int = 8080) -> int:
    """Find the first available port starting from start_port.

    Use this when 'Address already in use' errors occur.

    Args:
        start_port: Port number to start searching from (default 8080)

    Returns:
        Available port number, or -1 if none found
    """
    port = start_port
    while port < 65535:
        with contextlib.closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(('', port))
                return port
            except OSError:
                port += 1
    return -1


class ToolContext:
    """Maintains state across tool invocations."""

    def __init__(self, initial_cwd: str | Path | None = None):
        self.cwd = Path(initial_cwd) if initial_cwd else Path.cwd()

    def update_cwd(self, new_cwd: str | Path) -> None:
        """Update the current working directory."""
        new_path = Path(new_cwd)
        if new_path.is_absolute():
            self.cwd = new_path
        else:
            self.cwd = (self.cwd / new_path).resolve()


def is_forbidden_command(command: str) -> str | None:
    """Check if command uses forbidden interactive tools.

    Returns the forbidden command name if found, None otherwise.
    """
    # Extract the base command (first word or first word after pipes/semicolons)
    parts = re.split(r"[|;&]", command)
    for part in parts:
        words = part.strip().split()
        if words:
            cmd = words[0]
            if cmd in FORBIDDEN_COMMANDS:
                return cmd
    return None


def is_dangerous_command(command: str) -> str | None:
    """Check if command matches dangerous patterns.

    Returns description of danger if matched, None otherwise.
    """
    for pattern in DANGEROUS_PATTERNS:
        if re.search(pattern, command):
            return f"Matches dangerous pattern: {pattern}"
    return None


def truncate_output(output: str, max_chars: int = MAX_OUTPUT_CHARS) -> str:
    """Truncate output to last max_chars characters."""
    if len(output) <= max_chars:
        return output
    return f"[...truncated {len(output) - max_chars} chars...]\n" + output[-max_chars:]


def run_bash(
    command: str,
    context: ToolContext,
    timeout: int = 60,
    background: bool = False,
) -> BashResult:
    """Execute a bash command with safety checks.

    Args:
        command: The bash command to execute
        context: Tool context with current working directory
        timeout: Maximum seconds to wait (default 60)
        background: If True, run in background and return immediately with process_id

    Returns:
        BashResult with stdout, stderr, exit code, and status flags
        If background=True, stdout contains the process_id
    """
    # Check for forbidden commands
    forbidden = is_forbidden_command(command)
    if forbidden:
        return BashResult(
            command=command,
            stdout="",
            stderr=f"Command blocked: '{forbidden}' is an interactive command that cannot be run",
            exit_code=1,
            timed_out=False,
            blocked=True,
            block_reason=f"Interactive command: {forbidden}",
        )

    # Check for dangerous commands
    danger = is_dangerous_command(command)
    if danger:
        return BashResult(
            command=command,
            stdout="",
            stderr=f"Command blocked for security: {danger}",
            exit_code=1,
            timed_out=False,
            blocked=True,
            block_reason=danger,
        )

    # Detect problematic cd usage in compound commands
    # e.g., "cd /path && python3 server.py" - the shell interprets this wrong
    if re.match(r"^\s*cd\s+\S+.*[;&|]", command):
        return BashResult(
            command=command,
            stdout="",
            stderr="Error: 'cd' in compound commands is not supported. "
                   "The working directory is already set correctly. "
                   "Remove the 'cd ... &&' prefix and run the command directly.",
            exit_code=1,
            timed_out=False,
            blocked=True,
            block_reason="cd in compound command not supported",
        )

    # Handle standalone cd commands to track directory changes
    cd_match = re.match(r"^\s*cd\s+(.+?)\s*$", command)
    if cd_match:
        target = cd_match.group(1).strip("'\"")
        target_path = Path(target)
        if not target_path.is_absolute():
            target_path = context.cwd / target_path

        if target_path.exists() and target_path.is_dir():
            context.update_cwd(target_path)
            return BashResult(
                command=command,
                stdout=f"Changed directory to {context.cwd}",
                stderr="",
                exit_code=0,
                timed_out=False,
                blocked=False,
            )
        else:
            return BashResult(
                command=command,
                stdout="",
                stderr=f"cd: {target}: No such file or directory",
                exit_code=1,
                timed_out=False,
                blocked=False,
            )

    # Handle background mode
    if background:
        process_id, message = _bg_manager.start(command, context.cwd)
        if process_id:
            return BashResult(
                command=command,
                stdout=f"{message}\nUse check_output('{process_id}') to see logs.",
                stderr="",
                exit_code=0,
                timed_out=False,
                blocked=False,
            )
        else:
            return BashResult(
                command=command,
                stdout="",
                stderr=message,
                exit_code=1,
                timed_out=False,
                blocked=False,
            )

    # Execute the command
    timed_out = False
    try:
        result = subprocess.run(
            command,
            shell=True,
            cwd=str(context.cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
        )
        stdout = truncate_output(result.stdout)
        stderr = truncate_output(result.stderr)
        exit_code = result.returncode
    except subprocess.TimeoutExpired:
        stdout = ""
        stderr = f"Command timed out after {timeout} seconds"
        exit_code = 124  # Standard timeout exit code
        timed_out = True
    except Exception as e:
        stdout = ""
        stderr = f"Failed to execute command: {e}"
        exit_code = 1

    return BashResult(
        command=command,
        stdout=stdout,
        stderr=stderr,
        exit_code=exit_code,
        timed_out=timed_out,
        blocked=False,
    )


def write_file(path: str | Path, content: str, cwd: Path | None = None) -> tuple[bool, str]:
    """Write content to a file.

    Args:
        path: File path to write to (relative paths resolved against cwd)
        content: Content to write
        cwd: Working directory for relative paths

    Returns:
        Tuple of (success, message)
    """
    try:
        path = Path(path)
        if not path.is_absolute() and cwd:
            path = cwd / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return True, f"Successfully wrote {len(content)} bytes to {path}"
    except Exception as e:
        return False, f"Failed to write file: {e}"


def read_file(
    path: str | Path,
    start_line: int = 1,
    end_line: int | None = None,
    max_lines: int = 200,
    cwd: Path | None = None,
) -> tuple[bool, str]:
    """Read content from a file with line limits.

    Args:
        path: File path to read (relative paths resolved against cwd)
        start_line: First line to read (1-indexed)
        end_line: Last line to read (inclusive), None for max_lines after start
        max_lines: Maximum lines to return if end_line not specified
        cwd: Working directory for relative paths

    Returns:
        Tuple of (success, content_or_error)
    """
    try:
        path = Path(path)
        if not path.is_absolute() and cwd:
            path = cwd / path
        if not path.exists():
            return False, f"File not found: {path}"

        lines = path.read_text().splitlines()
        total_lines = len(lines)

        # Convert to 0-indexed
        start_idx = max(0, start_line - 1)

        if end_line is None:
            end_idx = min(start_idx + max_lines, total_lines)
        else:
            end_idx = min(end_line, total_lines)

        selected_lines = lines[start_idx:end_idx]
        content = "\n".join(selected_lines)

        header = f"[Lines {start_idx + 1}-{end_idx} of {total_lines}]\n"
        return True, header + content
    except Exception as e:
        return False, f"Failed to read file: {e}"
