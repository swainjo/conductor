"""Unit tests for tracker_rule.py (always-on tracker rule installer)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import tracker_rule  # noqa: E402

START = "<!-- conductor:tracker-rule:start -->"
END = "<!-- conductor:tracker-rule:end -->"
REPO_RULE = (
    Path(__file__).resolve().parents[3] / "rules" / "conductor_tracker_source_of_truth.md"
)


def _split(text: str) -> tuple[str, str]:
    """Return (frontmatter, body) of a rule file."""
    lines = text.split("\n")
    assert lines[0] == "---"
    end = lines.index("---", 1)
    return "\n".join(lines[1:end]), "\n".join(lines[end + 1 :]).strip("\n")


def _rule(tmp_path: Path, body: str = "# Rule\n\nDo the thing.") -> Path:
    path = tmp_path / "rule.md"
    path.write_text(f"---\ntrigger: always_on\ndescription: x\n---\n\n{body}\n\n")
    return path


def _block(body: str) -> str:
    return f"{START}\n{body}\n{END}\n"


def _ws(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    ws.mkdir()
    return ws


def test_repo_rule_frontmatter_and_length():
    front, body = _split(REPO_RULE.read_text())
    assert "trigger: always_on" in front.splitlines()
    assert any(line.startswith("description:") for line in front.splitlines())
    assert 0 < len(body.split("\n")) <= 20


def test_install_creates_agents_md(tmp_path, capsys):
    ws = _ws(tmp_path)
    rule = _rule(tmp_path)
    assert tracker_rule.main(["install", "--workspace", str(ws), "--rule-file", str(rule)]) == 0
    agents = ws / "AGENTS.md"
    assert agents.read_text() == _block("# Rule\n\nDo the thing.")
    assert str(agents) in capsys.readouterr().out


def test_install_idempotent(tmp_path):
    ws = _ws(tmp_path)
    rule = _rule(tmp_path)
    args = ["install", "--workspace", str(ws), "--rule-file", str(rule)]
    tracker_rule.main(args)
    first = (ws / "AGENTS.md").read_bytes()
    assert tracker_rule.main(args) == 0
    second = (ws / "AGENTS.md").read_bytes()
    assert first == second
    assert second.decode().count(START) == 1


def test_install_into_existing_claude_and_gemini(tmp_path, capsys):
    ws = _ws(tmp_path)
    (ws / "CLAUDE.md").write_text("# Claude\nkeep me\n")
    (ws / "GEMINI.md").write_text("# Gemini\nkeep me too")
    rule = _rule(tmp_path)
    assert tracker_rule.main(["install", "--workspace", str(ws), "--rule-file", str(rule)]) == 0
    assert not (ws / "AGENTS.md").exists()
    claude = (ws / "CLAUDE.md").read_text()
    gemini = (ws / "GEMINI.md").read_text()
    assert claude.startswith("# Claude\nkeep me\n")
    assert gemini.startswith("# Gemini\nkeep me too")
    assert claude.endswith(_block("# Rule\n\nDo the thing."))
    assert gemini.endswith(_block("# Rule\n\nDo the thing."))
    out = capsys.readouterr().out
    assert str(ws / "CLAUDE.md") in out and str(ws / "GEMINI.md") in out


def test_install_replaces_existing_block(tmp_path):
    ws = _ws(tmp_path)
    (ws / "AGENTS.md").write_text(f"before\n{START}\nold text\n{END}\nafter\n")
    rule = _rule(tmp_path, "new text")
    assert tracker_rule.main(["install", "--workspace", str(ws), "--rule-file", str(rule)]) == 0
    assert (ws / "AGENTS.md").read_text() == f"before\n{START}\nnew text\n{END}\nafter\n"


def test_start_without_end_fails(tmp_path, capsys):
    ws = _ws(tmp_path)
    original = f"x\n{START}\nhalf\n"
    (ws / "AGENTS.md").write_text(original)
    rule = _rule(tmp_path)
    assert tracker_rule.main(["install", "--workspace", str(ws), "--rule-file", str(rule)]) == 1
    assert (ws / "AGENTS.md").read_text() == original
    assert capsys.readouterr().err


def test_missing_rule_file_fails(tmp_path, capsys):
    ws = _ws(tmp_path)
    code = tracker_rule.main(
        ["install", "--workspace", str(ws), "--rule-file", str(tmp_path / "nope.md")]
    )
    assert code == 1
    assert capsys.readouterr().err
    assert not (ws / "AGENTS.md").exists()


def test_missing_workspace_fails(tmp_path):
    rule = _rule(tmp_path)
    code = tracker_rule.main(
        ["install", "--workspace", str(tmp_path / "absent"), "--rule-file", str(rule)]
    )
    assert code == 1


def test_rule_without_frontmatter_uses_whole_text(tmp_path):
    ws = _ws(tmp_path)
    rule = tmp_path / "plain.md"
    rule.write_text("\nplain body\n\n")
    assert tracker_rule.main(["install", "--workspace", str(ws), "--rule-file", str(rule)]) == 0
    assert (ws / "AGENTS.md").read_text() == _block("plain body")


def test_default_rule_file_installs(tmp_path):
    ws = _ws(tmp_path)
    assert tracker_rule.main(["install", "--workspace", str(ws)]) == 0
    _, body = _split(REPO_RULE.read_text())
    assert (ws / "AGENTS.md").read_text() == _block(body)


def test_append_adds_newline_when_missing(tmp_path):
    ws = _ws(tmp_path)
    (ws / "AGENTS.md").write_text("no trailing newline")
    rule = _rule(tmp_path, "b")
    tracker_rule.main(["install", "--workspace", str(ws), "--rule-file", str(rule)])
    assert (ws / "AGENTS.md").read_text() == "no trailing newline\n" + _block("b")


def test_no_command_exits_nonzero():
    with pytest.raises(SystemExit) as exc:
        tracker_rule.main([])
    assert exc.value.code != 0
