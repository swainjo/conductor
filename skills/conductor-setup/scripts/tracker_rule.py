#!/usr/bin/env python3
"""Install the always-on tracker rule into agent instruction files.

Usage: tracker_rule.py install --workspace DIR [--rule-file PATH]

The rule body (the rule file without its frontmatter) is written between two
marker lines in every existing AGENTS.md / CLAUDE.md / GEMINI.md at the
workspace root, or into a new AGENTS.md if none exists. Re-running is safe.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import NoReturn

START_MARKER = "<!-- conductor:tracker-rule:start -->"
END_MARKER = "<!-- conductor:tracker-rule:end -->"
INSTRUCTION_FILES = ("AGENTS.md", "CLAUDE.md", "GEMINI.md")
DEFAULT_RULE_FILE = (
    Path(__file__).resolve().parents[3]
    / "rules"
    / "conductor_tracker_source_of_truth.md"
)


class InstallError(Exception):
    """Raised when the rule cannot be installed."""


def read_rule_body(rule_file: Path) -> str:
    """Return the rule body, without frontmatter or blank edge lines.

    Args:
        rule_file: Path to the rule markdown file.

    Returns:
        The text after the closing frontmatter ``---`` (or the whole text if
        there is no frontmatter), with leading and trailing blank lines
        stripped.

    Raises:
        InstallError: If the file cannot be read or is not valid UTF-8.
    """
    try:
        text = rule_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise InstallError(f"cannot read rule file {rule_file}: {exc}") from exc
    lines = text.split("\n")
    if lines and lines[0].strip() == "---":
        for index in range(1, len(lines)):
            if lines[index].strip() == "---":
                lines = lines[index + 1 :]
                break
    return "\n".join(lines).strip("\n")


def apply_block(content: str, body: str) -> str:
    """Return ``content`` with the marker block inserted or replaced.

    Args:
        content: Current text of an instruction file (may be empty).
        body: Rule body to place between the markers.

    Returns:
        The new file text. An existing block is replaced in place; otherwise
        the block is appended at the end.

    Raises:
        InstallError: If the start marker is present without an end marker.
    """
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
    """Write the rule block into the workspace's instruction files.

    Args:
        workspace: Project root directory.
        rule_file: Path to the rule markdown file.

    Returns:
        The paths written.

    Raises:
        InstallError: If the workspace or rule file is unusable, an
            instruction file is not valid UTF-8, or a marker pair is broken.
    """
    if not workspace.is_dir():
        raise InstallError(f"workspace is not a directory: {workspace}")
    body = read_rule_body(rule_file)
    targets = [
        workspace / name
        for name in INSTRUCTION_FILES
        if (workspace / name).is_file()
    ]
    if not targets:
        targets = [workspace / "AGENTS.md"]
    # Compute every update before writing, so a marker or decoding error
    # leaves all files untouched. A write failure part-way can still leave
    # earlier files written; re-running recovers.
    updates = []
    for path in targets:
        try:
            existing = path.read_text(encoding="utf-8") if path.exists() else ""
            updates.append((path, apply_block(existing, body)))
        except (OSError, UnicodeDecodeError, InstallError) as exc:
            raise InstallError(f"{path}: {exc}") from exc
    for path, new_content in updates:
        path.write_text(new_content, encoding="utf-8")
    return targets


class _Parser(argparse.ArgumentParser):
    """ArgumentParser whose usage errors exit 1, not argparse's 2."""

    def error(self, message: str) -> NoReturn:
        """Print usage and the message to stderr, then exit 1.

        Args:
            message: The argparse error message.

        Raises:
            SystemExit: Always, with code 1.
        """
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def main(argv: list[str] | None = None) -> int:
    """Run the command line interface.

    Args:
        argv: Argument list; defaults to ``sys.argv[1:]``.

    Returns:
        0 on success, 1 on failure. Failures are reported on stderr as an
        ``error:`` line; ``InstallError`` is caught here and not raised.
    """
    parser = _Parser(description=__doc__)
    sub = parser.add_subparsers(
        dest="command", required=True, parser_class=_Parser
    )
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
