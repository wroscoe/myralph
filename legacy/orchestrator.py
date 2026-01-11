#!/usr/bin/env python3
"""
Orchestrator - Combines aider (code) with command execution.

Workflow:
1. Run setup commands (npm install, etc.)
2. Run aider to write/edit code
3. Run test/verification commands
"""

import argparse
import subprocess
import sys
import os
from pathlib import Path


def run_command(cmd: str, cwd: str = None, timeout: int = 300) -> tuple[bool, str]:
    """Run a shell command and return (success, output)."""
    print(f"\n{'='*60}")
    print(f"🔧 Running: {cmd}")
    print(f"{'='*60}")

    try:
        result = subprocess.run(
            cmd,
            shell=True,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        output = result.stdout + result.stderr
        print(output[:2000])  # Truncate long output

        if result.returncode == 0:
            print(f"✅ Command succeeded")
            return True, output
        else:
            print(f"❌ Command failed (exit code {result.returncode})")
            return False, output

    except subprocess.TimeoutExpired:
        print(f"⏰ Command timed out after {timeout}s")
        return False, "Timeout"
    except Exception as e:
        print(f"❌ Error: {e}")
        return False, str(e)


def run_aider(files: list[str], message: str, test_cmd: str = None, cwd: str = None) -> bool:
    """Run aider_loop on files with a message."""
    print(f"\n{'='*60}")
    print(f"🤖 Running aider")
    print(f"   Files: {', '.join(files)}")
    print(f"   Task: {message[:50]}...")
    print(f"{'='*60}")

    # Build aider_loop command
    script_dir = Path(__file__).parent
    aider_loop = script_dir / "aider_loop.py"

    cmd = [sys.executable, str(aider_loop)]
    cmd.extend(files)
    cmd.extend(["-m", message])
    cmd.extend(["--max-turns", "15", "--max-time", "300"])

    if test_cmd:
        cmd.extend(["--test-cmd", test_cmd])

    try:
        result = subprocess.run(
            cmd,
            cwd=cwd,
            timeout=360,
        )
        return result.returncode == 0
    except Exception as e:
        print(f"❌ Aider error: {e}")
        return False


def main():
    parser = argparse.ArgumentParser(
        description="Orchestrate aider + command execution for project setup"
    )
    parser.add_argument(
        "project_dir",
        help="Project directory to work in"
    )
    parser.add_argument(
        "--setup-cmd",
        action="append",
        default=[],
        help="Setup commands to run before aider (can use multiple times)"
    )
    parser.add_argument(
        "--aider-files",
        nargs="+",
        help="Files to pass to aider"
    )
    parser.add_argument(
        "--aider-message", "-m",
        help="Message/task for aider"
    )
    parser.add_argument(
        "--test-cmd",
        help="Test command for aider to run after edits"
    )
    parser.add_argument(
        "--verify-cmd",
        action="append",
        default=[],
        help="Verification commands to run after aider (can use multiple times)"
    )

    args = parser.parse_args()

    project_dir = os.path.abspath(args.project_dir)
    print(f"\n🚀 Orchestrator starting")
    print(f"   Project: {project_dir}")

    # Change to project directory
    os.chdir(project_dir)

    # Phase 1: Setup commands
    if args.setup_cmd:
        print(f"\n📦 Phase 1: Setup ({len(args.setup_cmd)} commands)")
        for cmd in args.setup_cmd:
            success, _ = run_command(cmd, cwd=project_dir)
            if not success:
                print(f"❌ Setup failed, aborting")
                sys.exit(1)

    # Phase 2: Aider
    if args.aider_files and args.aider_message:
        print(f"\n🤖 Phase 2: Aider")
        success = run_aider(
            args.aider_files,
            args.aider_message,
            test_cmd=args.test_cmd,
            cwd=project_dir
        )
        if not success:
            print(f"⚠️  Aider had issues, continuing to verification...")

    # Phase 3: Verification
    if args.verify_cmd:
        print(f"\n✅ Phase 3: Verification ({len(args.verify_cmd)} commands)")
        all_passed = True
        for cmd in args.verify_cmd:
            success, _ = run_command(cmd, cwd=project_dir)
            if not success:
                all_passed = False

        if all_passed:
            print(f"\n🎉 All verifications passed!")
        else:
            print(f"\n⚠️  Some verifications failed")
            sys.exit(1)

    print(f"\n✨ Orchestrator complete")


if __name__ == "__main__":
    main()
