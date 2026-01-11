"""Repository map generation for codebase navigation."""

import ast
import os
from dataclasses import dataclass, field
from pathlib import Path

# Directories to skip
SKIP_DIRS = {
    ".git", ".svn", ".hg",
    "node_modules", "vendor", "bower_components",
    "__pycache__", ".pytest_cache", ".mypy_cache",
    "venv", "env", ".venv", ".env",
    "dist", "build", "target", "out",
    ".idea", ".vscode", ".eclipse",
    "coverage", ".coverage", "htmlcov",
    ".tox", ".nox",
    "eggs", "*.egg-info",
}

# File extensions to analyze for symbols
CODE_EXTENSIONS = {
    ".py": "python",
    ".js": "javascript",
    ".ts": "typescript",
    ".jsx": "javascript",
    ".tsx": "typescript",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".rb": "ruby",
    ".php": "php",
    ".c": "c",
    ".cpp": "cpp",
    ".h": "c",
    ".hpp": "cpp",
}


@dataclass
class FileInfo:
    """Information about a file."""
    path: str
    size: int
    language: str | None = None
    symbols: list[str] = field(default_factory=list)


@dataclass
class RepoMap:
    """Map of a repository."""
    root: str
    files: list[FileInfo] = field(default_factory=list)
    tree: str = ""

    def to_text(self, max_files: int = 100) -> str:
        """Generate a text representation of the repo map."""
        lines = [
            f"# Repository Map: {self.root}",
            "",
            "## Directory Structure",
            "```",
            self.tree,
            "```",
            "",
        ]

        # Group files by directory
        files_with_symbols = [f for f in self.files if f.symbols]

        if files_with_symbols:
            lines.extend([
                "## Key Symbols",
                "",
            ])

            for file_info in files_with_symbols[:max_files]:
                rel_path = file_info.path
                lines.append(f"### {rel_path}")
                for symbol in file_info.symbols[:20]:  # Limit symbols per file
                    lines.append(f"  - {symbol}")
                lines.append("")

        return "\n".join(lines)


def should_skip_dir(dirname: str) -> bool:
    """Check if directory should be skipped."""
    return dirname in SKIP_DIRS or dirname.startswith(".")


def extract_python_symbols(filepath: Path) -> list[str]:
    """Extract class and function definitions from Python file."""
    symbols = []
    try:
        content = filepath.read_text(encoding="utf-8", errors="ignore")
        tree = ast.parse(content)

        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                methods = []
                for item in node.body:
                    if isinstance(item, ast.FunctionDef):
                        methods.append(item.name)
                method_str = f"({', '.join(methods[:5])})" if methods else ""
                symbols.append(f"class {node.name}{method_str}")
            elif isinstance(node, ast.FunctionDef):
                # Only top-level functions
                if isinstance(node, ast.FunctionDef):
                    # Check if it's a top-level function (not a method)
                    for parent in ast.walk(tree):
                        if isinstance(parent, ast.Module):
                            if node in parent.body:
                                symbols.append(f"def {node.name}()")
                                break
    except (SyntaxError, UnicodeDecodeError):
        pass

    return symbols


def extract_symbols_simple(filepath: Path, language: str) -> list[str]:
    """Simple regex-based symbol extraction for non-Python files."""
    import re
    symbols = []

    try:
        content = filepath.read_text(encoding="utf-8", errors="ignore")
        lines = content.split("\n")

        patterns = {
            "javascript": [
                (r"^(?:export\s+)?(?:async\s+)?function\s+(\w+)", "function"),
                (r"^(?:export\s+)?class\s+(\w+)", "class"),
                (r"^const\s+(\w+)\s*=\s*(?:async\s+)?\(", "function"),
            ],
            "typescript": [
                (r"^(?:export\s+)?(?:async\s+)?function\s+(\w+)", "function"),
                (r"^(?:export\s+)?class\s+(\w+)", "class"),
                (r"^(?:export\s+)?interface\s+(\w+)", "interface"),
                (r"^(?:export\s+)?type\s+(\w+)", "type"),
            ],
            "go": [
                (r"^func\s+(?:\([^)]+\)\s+)?(\w+)", "func"),
                (r"^type\s+(\w+)\s+struct", "struct"),
                (r"^type\s+(\w+)\s+interface", "interface"),
            ],
            "rust": [
                (r"^(?:pub\s+)?fn\s+(\w+)", "fn"),
                (r"^(?:pub\s+)?struct\s+(\w+)", "struct"),
                (r"^(?:pub\s+)?enum\s+(\w+)", "enum"),
                (r"^(?:pub\s+)?trait\s+(\w+)", "trait"),
            ],
            "java": [
                (r"(?:public|private|protected)?\s*class\s+(\w+)", "class"),
                (r"(?:public|private|protected)?\s*interface\s+(\w+)", "interface"),
                (r"(?:public|private|protected)?\s*(?:static\s+)?(?:\w+\s+)+(\w+)\s*\(", "method"),
            ],
            "ruby": [
                (r"^class\s+(\w+)", "class"),
                (r"^module\s+(\w+)", "module"),
                (r"^\s*def\s+(\w+)", "def"),
            ],
        }

        lang_patterns = patterns.get(language, [])

        for line in lines[:500]:  # Limit line scanning
            for pattern, kind in lang_patterns:
                match = re.match(pattern, line.strip())
                if match:
                    symbols.append(f"{kind} {match.group(1)}")
                    break
    except (UnicodeDecodeError, IOError):
        pass

    return symbols[:30]  # Limit symbols


def generate_tree(root: Path, prefix: str = "", max_depth: int = 4, current_depth: int = 0) -> list[str]:
    """Generate a directory tree representation."""
    if current_depth >= max_depth:
        return []

    lines = []

    try:
        entries = sorted(root.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower()))
    except PermissionError:
        return []

    # Filter entries
    entries = [e for e in entries if not should_skip_dir(e.name)]

    # Limit entries per directory
    if len(entries) > 20:
        entries = entries[:20]
        truncated = True
    else:
        truncated = False

    for i, entry in enumerate(entries):
        is_last = (i == len(entries) - 1) and not truncated
        connector = "└── " if is_last else "├── "

        if entry.is_dir():
            lines.append(f"{prefix}{connector}{entry.name}/")
            extension = "    " if is_last else "│   "
            lines.extend(generate_tree(entry, prefix + extension, max_depth, current_depth + 1))
        else:
            lines.append(f"{prefix}{connector}{entry.name}")

    if truncated:
        lines.append(f"{prefix}└── ... (more files)")

    return lines


def generate_repo_map(root_path: str | Path, max_files: int = 200) -> RepoMap:
    """Generate a repository map for the given path.

    Args:
        root_path: Root directory to map
        max_files: Maximum number of files to include

    Returns:
        RepoMap with file information and symbols
    """
    root = Path(root_path).resolve()
    repo_map = RepoMap(root=str(root))

    # Generate tree
    tree_lines = [root.name + "/"]
    tree_lines.extend(generate_tree(root))
    repo_map.tree = "\n".join(tree_lines)

    # Walk the directory and collect file info
    file_count = 0

    for dirpath, dirnames, filenames in os.walk(root):
        # Filter out skip directories
        dirnames[:] = [d for d in dirnames if not should_skip_dir(d)]

        for filename in filenames:
            if file_count >= max_files:
                break

            filepath = Path(dirpath) / filename
            rel_path = str(filepath.relative_to(root))

            # Skip hidden files
            if filename.startswith("."):
                continue

            try:
                size = filepath.stat().st_size
            except OSError:
                continue

            # Determine language and extract symbols
            ext = filepath.suffix.lower()
            language = CODE_EXTENSIONS.get(ext)
            symbols = []

            if language and size < 500_000:  # Skip very large files
                if language == "python":
                    symbols = extract_python_symbols(filepath)
                else:
                    symbols = extract_symbols_simple(filepath, language)

            repo_map.files.append(FileInfo(
                path=rel_path,
                size=size,
                language=language,
                symbols=symbols,
            ))
            file_count += 1

        if file_count >= max_files:
            break

    return repo_map


if __name__ == "__main__":
    import sys

    path = sys.argv[1] if len(sys.argv) > 1 else "."
    repo_map = generate_repo_map(path)
    print(repo_map.to_text())
