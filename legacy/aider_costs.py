#!/usr/bin/env python3
"""
Aider Costs - Show cost breakdown from aider sessions.

Usage:
    python aider_costs.py                    # Current directory
    python aider_costs.py /path/to/project   # Specific project
    python aider_costs.py -l requests.jsonl  # From log file
"""

import argparse
import json
import re
import sys
from pathlib import Path
from datetime import datetime


def parse_chat_history(history_file: Path) -> list[dict]:
    """Parse .aider.chat.history.md for cost info."""
    if not history_file.exists():
        return []

    costs = []
    current_session = None
    current_model = None

    with open(history_file, 'r') as f:
        for line in f:
            # Track session starts
            if line.startswith('# aider chat started at'):
                match = re.search(r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})', line)
                if match:
                    current_session = match.group(1)

            # Track model
            if 'Main model:' in line:
                match = re.search(r'Main model: (\S+)', line)
                if match:
                    current_model = match.group(1)

            # Extract cost lines
            # Format: > Tokens: 2.9k sent, 6.6k received. Cost: $0.54 message, $0.54 session.
            if line.startswith('> Tokens:'):
                match = re.search(
                    r'Tokens: ([\d.]+k?) sent, ([\d.]+k?) received\. Cost: \$([\d.]+) message, \$([\d.]+) session',
                    line
                )
                if match:
                    def parse_tokens(t):
                        if t.endswith('k'):
                            return int(float(t[:-1]) * 1000)
                        return int(t)

                    costs.append({
                        'session': current_session,
                        'model': current_model or 'unknown',
                        'tokens_sent': parse_tokens(match.group(1)),
                        'tokens_received': parse_tokens(match.group(2)),
                        'cost_message': float(match.group(3)),
                        'cost_session': float(match.group(4)),
                    })

    return costs


def parse_jsonl_log(log_file: Path) -> list[dict]:
    """Parse JSONL analytics log for cost info."""
    if not log_file.exists():
        return []

    costs = []
    with open(log_file, 'r') as f:
        for line in f:
            try:
                event = json.loads(line)
                # Look for message_send events with cost info
                if event.get('event') == 'message_send':
                    props = event.get('properties', {})
                    if 'total_cost' in props:
                        costs.append({
                            'time': datetime.fromtimestamp(event.get('time', 0)).strftime('%Y-%m-%d %H:%M:%S'),
                            'model': props.get('main_model', 'unknown'),
                            'tokens_sent': props.get('prompt_tokens', 0),
                            'tokens_received': props.get('completion_tokens', 0),
                            'cost_message': props.get('message_cost', 0),
                            'cost_session': props.get('total_cost', 0),
                        })
            except json.JSONDecodeError:
                continue

    return costs


def format_tokens(n: int) -> str:
    """Format token count nicely."""
    if n >= 1000:
        return f"{n/1000:.1f}k"
    return str(n)


def print_costs(costs: list[dict], title: str = "Aider Costs"):
    """Print cost breakdown."""
    if not costs:
        print("No cost data found.")
        return

    print(f"\n{'='*70}")
    print(f" {title}")
    print(f"{'='*70}")
    print(f"{'#':<4} {'Model':<35} {'Sent':>8} {'Recv':>8} {'Cost':>8}")
    print(f"{'-'*70}")

    total_sent = 0
    total_recv = 0
    total_cost = 0

    for i, c in enumerate(costs, 1):
        model = c['model']
        if len(model) > 33:
            model = '...' + model[-30:]

        print(f"{i:<4} {model:<35} {format_tokens(c['tokens_sent']):>8} {format_tokens(c['tokens_received']):>8} ${c['cost_message']:>6.2f}")

        total_sent += c['tokens_sent']
        total_recv += c['tokens_received']
        total_cost += c['cost_message']

    print(f"{'-'*70}")
    print(f"{'TOTAL':<40} {format_tokens(total_sent):>8} {format_tokens(total_recv):>8} ${total_cost:>6.2f}")
    print(f"{'='*70}\n")

    # Summary stats
    print(f"📊 Summary:")
    print(f"   Requests: {len(costs)}")
    print(f"   Total tokens: {format_tokens(total_sent + total_recv)} ({format_tokens(total_sent)} sent, {format_tokens(total_recv)} received)")
    print(f"   Total cost: ${total_cost:.2f}")
    if costs:
        print(f"   Avg cost/request: ${total_cost/len(costs):.3f}")


def main():
    parser = argparse.ArgumentParser(
        description="Show cost breakdown from aider sessions"
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Project directory or specific file (default: current directory)"
    )
    parser.add_argument(
        "-l", "--log-file",
        help="Parse JSONL analytics log file instead of chat history"
    )
    parser.add_argument(
        "-a", "--all",
        action="store_true",
        help="Search all subdirectories for .aider.chat.history.md files"
    )

    args = parser.parse_args()

    if args.log_file:
        # Parse JSONL log
        log_path = Path(args.log_file)
        costs = parse_jsonl_log(log_path)
        print_costs(costs, f"Costs from {log_path.name}")

    elif args.all:
        # Search all subdirectories
        base = Path(args.path)
        all_costs = []
        for history_file in base.rglob('.aider.chat.history.md'):
            costs = parse_chat_history(history_file)
            if costs:
                print(f"\n📁 {history_file.parent}")
                print_costs(costs, f"Costs from {history_file.parent.name}")
                all_costs.extend(costs)

        if len(all_costs) > len(costs):
            print("\n" + "="*70)
            print(" GRAND TOTAL (all projects)")
            print("="*70)
            total = sum(c['cost_message'] for c in all_costs)
            print(f"   Total requests: {len(all_costs)}")
            print(f"   Total cost: ${total:.2f}")

    else:
        # Single directory
        path = Path(args.path)
        if path.is_file():
            history_file = path
        else:
            history_file = path / '.aider.chat.history.md'

        costs = parse_chat_history(history_file)
        print_costs(costs, f"Costs from {path.name if path.is_dir() else path.parent.name}")


if __name__ == "__main__":
    main()
