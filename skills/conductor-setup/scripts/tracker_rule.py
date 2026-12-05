#!/usr/bin/env python3
"""Install the always-on tracker rule into a project's agent instruction files.

Usage: tracker_rule.py install --workspace DIR [--rule-file PATH]

The rule body (the rule file without its frontmatter) is written between two
marker lines in every existing AGENTS.md / CLAUDE.md / GEMINI.md at the
workspace root, or into a new AGENTS.md if none exists. Re-running is safe.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

START_MARKER = "<!-- conductor:tracker-rule:start -->"
END_MARKER = "<!-- conductor:tracker-rule:end -->"
INSTRUCTION_FILES = ("AGENTS.md", "CLAUDE.md", "GEMINI.md")
DEFAULT_RULE_FILE = (
    Path(__file__).resolve().parents[3] / "rules" / "conductor_tracker_source_of_truth.md"
)


class InstallError(Exception):
    """Raised when the rule cannot be installed."""


def read_rule_body(rule_file: Path) -> str:
    """Return the rule body: text after the closing frontmatter ``---``, stripped of blank edge lines."""
    try:
        text = rule_file.read_text(encoding="utf-8")
    except OSError as exc:
        raise InstallError(f"cannot read rule file {rule_file}: {exc}") from exc
    lines = text.split("\n")
    if lines and lines[0].strip() == "---":
        for index in range(1, len(lines)):
            if lines[index].strip() == "---":
                lines = lines[index + 1 :]
                break
    return "\n".join(lines).strip("\n")


def apply_block(content: str, body: str) -> str:
    """Return ``content`` with the marker block inserted or replaced."""
    block = f"{START_MARKER}\n{body}\n{END_MARKER}\n"
    start = content.find(START_MARKER)
    if start == -1:
        if content and not content.endswith("\n"):
            content += "\n"
        return content + block
    end = content.find(END_MARKER, start)
    if end == -1:
        raise InstallError("start marker found without end marker")
    end += len(END_MARKER)
    if content[end : end + 1] == "\n":
        end += 1
    return content[:start] + block + content[end:]


def install(workspace: Path, rule_file: Path) -> list[Path]:
    """Write the rule block into the workspace's instruction files; return paths written."""
    if not workspace.is_dir():
        raise InstallError(f"workspace is not a directory: {workspace}")
    body = read_rule_body(rule_file)
    targets = [workspace / name for name in INSTRUCTION_FILES if (workspace / name).is_file()]
    if not targets:
        targets = [workspace / "AGENTS.md"]
    # Compute everything first so a failure leaves all files untouched.
    updates = []
    for path in targets:
        existing = path.read_text(encoding="utf-8") if path.exists() else ""
        try:
            updates.append((path, apply_block(existing, body)))
        except InstallError as exc:
            raise InstallError(f"{path}: {exc}") from exc
    for path, new_content in updates:
        path.write_text(new_content, encoding="utf-8")
    return targets


def main(argv: list[str] | None = None) -> int:
    """CLI entry point. Returns 0 on success, 1 on failure."""
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    inst = sub.add_parser("install", help="install the tracker rule block")
    inst.add_argument("--workspace", required=True, type=Path)
    inst.add_argument("--rule-file", type=Path, default=DEFAULT_RULE_FILE)
    args = parser.parse_args(argv)
    try:
        written = install(args.workspace, args.rule_file)
    except (InstallError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for path in written:
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
