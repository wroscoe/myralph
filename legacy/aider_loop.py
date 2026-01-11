#!/usr/bin/env python3
"""
Aider Loop - A simple supervisor that escalates models when aider gets stuck.

Usage:
    python aider_loop.py "your task here"
    python aider_loop.py  # interactive mode
"""

import argparse
import os
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from typing import Optional

# Model escalation path
MODELS = [
    "sonnet",  # Start here
    "opus",    # Escalate to this
]

# Stuck detection patterns in aider output
STUCK_PATTERNS = [
    r"I cannot|I can't|I'm unable|I am unable",
    r"I don't have access|I don't have the ability",
    r"Error:|error:|Exception:|Traceback",
    r"failed to|Failed to|FAILED",
    r"I apologize|I'm sorry but",
    r"Let me try a different approach",  # Often means spinning
]

# Patterns that indicate progress (reset stuck counter)
PROGRESS_PATTERNS = [
    r"Applied edit to",
    r"Wrote file",
    r"Created file",
    r"Commit [a-f0-9]+",
]


@dataclass
class LoopConfig:
    max_turns_per_model: int = 10      # Max aider turns before escalating
    max_time_per_model: int = 300      # Max seconds (5 min) before escalating
    stuck_threshold: int = 3           # How many stuck patterns before escalating
    cooldown_after_progress: int = 2   # Reset stuck counter after N progress events


class AiderSupervisor:
    def __init__(self, task: Optional[str] = None, files: Optional[list[str]] = None, config: Optional[LoopConfig] = None, test_cmd: Optional[str] = None, verbose: bool = False, log_file: Optional[str] = None):
        self.task = task
        self.files = files or []
        self.config = config or LoopConfig()
        self.test_cmd = test_cmd
        self.verbose = verbose
        self.log_file = log_file
        self.current_model_idx = 0
        self.turn_count = 0
        self.stuck_count = 0
        self.progress_count = 0
        self.start_time = 0
        self.output_buffer = []

    @property
    def current_model(self) -> str:
        return MODELS[min(self.current_model_idx, len(MODELS) - 1)]

    @property
    def is_max_model(self) -> bool:
        return self.current_model_idx >= len(MODELS) - 1

    def escalate(self) -> bool:
        """Move to next model. Returns False if already at max."""
        if self.is_max_model:
            return False
        self.current_model_idx += 1
        self.reset_counters()
        print(f"\n{'='*60}")
        print(f"⬆️  ESCALATING TO: {self.current_model.upper()}")
        print(f"{'='*60}\n")
        return True

    def reset_counters(self):
        self.turn_count = 0
        self.stuck_count = 0
        self.progress_count = 0
        self.start_time = time.time()
        self.output_buffer = []

    def check_line(self, line: str) -> tuple[bool, bool]:
        """Check a line for stuck/progress patterns. Returns (is_stuck, is_progress)."""
        is_stuck = any(re.search(p, line, re.IGNORECASE) for p in STUCK_PATTERNS)
        is_progress = any(re.search(p, line, re.IGNORECASE) for p in PROGRESS_PATTERNS)
        return is_stuck, is_progress

    def should_escalate(self) -> tuple[bool, str]:
        """Check if we should escalate. Returns (should_escalate, reason)."""
        # Time limit
        elapsed = time.time() - self.start_time
        if elapsed > self.config.max_time_per_model:
            return True, f"Time limit ({self.config.max_time_per_model}s) exceeded"

        # Turn limit
        if self.turn_count > self.config.max_turns_per_model:
            return True, f"Turn limit ({self.config.max_turns_per_model}) exceeded"

        # Stuck pattern threshold
        if self.stuck_count >= self.config.stuck_threshold:
            return True, f"Stuck patterns detected ({self.stuck_count}x)"

        return False, ""

    def build_aider_command(self) -> list[str]:
        """Build the aider command with current model."""
        cmd = ["aider", f"--model", f"anthropic/claude-{self.current_model}-4-20250514"]

        # Verbose mode - shows detailed API info
        if self.verbose:
            cmd.append("--verbose")

        # Log requests to file
        if self.log_file:
            cmd.extend(["--analytics-log", self.log_file])

        # Auto-accept prompts when running non-interactively
        if self.task:
            cmd.append("--yes")
            cmd.extend(["--message", self.task])

        # Add test command if provided (runs after each edit)
        if self.test_cmd:
            cmd.append("--auto-test")
            cmd.extend(["--test-cmd", self.test_cmd])

        # Add files to edit
        cmd.extend(self.files)

        return cmd

    def run_aider(self) -> int:
        """Run aider and monitor output. Returns exit code."""
        cmd = self.build_aider_command()
        print(f"🚀 Running: {' '.join(cmd)}")
        print(f"   Model: {self.current_model} | Turn limit: {self.config.max_turns_per_model} | Time limit: {self.config.max_time_per_model}s")
        print("-" * 60)

        self.reset_counters()

        # Run aider with PTY for proper terminal handling
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=sys.stdin if not self.task else subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )

        try:
            for line in process.stdout:
                # Print line to user
                print(line, end='')
                self.output_buffer.append(line)

                # Check for patterns
                is_stuck, is_progress = self.check_line(line)

                if is_progress:
                    self.progress_count += 1
                    if self.progress_count >= self.config.cooldown_after_progress:
                        self.stuck_count = max(0, self.stuck_count - 1)
                        self.progress_count = 0

                if is_stuck:
                    self.stuck_count += 1
                    print(f"   [stuck signal #{self.stuck_count}]", file=sys.stderr)

                # Count turns (aider prompts)
                if ">" in line and line.strip().endswith(">"):
                    self.turn_count += 1

                # Check if we should escalate
                should_esc, reason = self.should_escalate()
                if should_esc and not self.is_max_model:
                    print(f"\n⚠️  {reason} - will escalate after this response", file=sys.stderr)
                    process.terminate()
                    process.wait(timeout=5)
                    return -1  # Signal to escalate

        except KeyboardInterrupt:
            process.terminate()
            raise

        return process.wait()

    def run(self) -> int:
        """Main loop - run aider, escalate if needed."""
        print(f"\n{'='*60}")
        print("🔄 AIDER LOOP - Model Escalation Supervisor")
        print(f"   Models: {' → '.join(MODELS)}")
        if self.task:
            print(f"   Task: {self.task[:50]}{'...' if len(self.task) > 50 else ''}")
        if self.verbose:
            print(f"   Verbose: ON (detailed API info)")
        if self.log_file:
            print(f"   Log file: {self.log_file}")
        print(f"{'='*60}\n")

        while True:
            try:
                exit_code = self.run_aider()

                if exit_code == -1:  # Escalation signal
                    if self.escalate():
                        continue  # Try again with bigger model
                    else:
                        print("❌ Already at maximum model, cannot escalate further")
                        return 1

                if exit_code == 0:
                    print("\n✅ Aider completed successfully!")
                    return 0

                # Non-zero exit - try escalating
                print(f"\n⚠️  Aider exited with code {exit_code}")
                if not self.is_max_model:
                    if self.escalate():
                        continue

                return exit_code

            except KeyboardInterrupt:
                print("\n\n👋 Interrupted by user")
                return 130


def main():
    parser = argparse.ArgumentParser(
        description="Run aider with automatic model escalation when stuck"
    )
    parser.add_argument(
        "files",
        nargs="*",
        help="Files to edit (passed to aider)"
    )
    parser.add_argument(
        "-m", "--message",
        dest="task",
        help="Task/message to give aider"
    )
    parser.add_argument(
        "--max-turns",
        type=int,
        default=10,
        help="Max turns per model before escalating (default: 10)"
    )
    parser.add_argument(
        "--max-time",
        type=int,
        default=300,
        help="Max seconds per model before escalating (default: 300)"
    )
    parser.add_argument(
        "--stuck-threshold",
        type=int,
        default=3,
        help="How many stuck patterns before escalating (default: 3)"
    )
    parser.add_argument(
        "-t", "--test-cmd",
        help="Test command to run after each edit (e.g., 'python3 -m pytest')"
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Enable verbose output (shows detailed API request info)"
    )
    parser.add_argument(
        "-l", "--log-file",
        help="Save API request analytics to this file (JSONL format)"
    )

    args = parser.parse_args()

    config = LoopConfig(
        max_turns_per_model=args.max_turns,
        max_time_per_model=args.max_time,
        stuck_threshold=args.stuck_threshold,
    )

    supervisor = AiderSupervisor(
        task=args.task,
        files=args.files,
        config=config,
        test_cmd=args.test_cmd,
        verbose=args.verbose,
        log_file=args.log_file,
    )
    sys.exit(supervisor.run())


if __name__ == "__main__":
    main()
