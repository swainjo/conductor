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
    Path(__file__).resolve().parents[3]
    / "rules"
    / "conductor_tracker_source_of_truth.md"
)
DEFAULT_BODY = "# Rule\n\nDo the thing."


def _split(text: str) -> tuple[str, str]:
    """Return (frontmatter, body) of a rule file."""
    lines = text.split("\n")
    assert lines[0] == "---"
    end = lines.index("---", 1)
    return "\n".join(lines[1:end]), "\n".join(lines[end + 1 :]).strip("\n")


def _rule(tmp_path: Path, body: str = DEFAULT_BODY) -> Path:
    path = tmp_path / "rule.md"
    front = "---\ntrigger: always_on\ndescription: x\n---\n\n"
    path.write_text(f"{front}{body}\n\n")
    return path


def _block(body: str) -> str:
    return f"{START}\n{body}\n{END}\n"


def _ws(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    ws.mkdir()
    return ws


def _run(ws: Path, rule: Path) -> int:
    return tracker_rule.main(
        ["install", "--workspace", str(ws), "--rule-file", str(rule)]
    )


def test_repo_rule_frontmatter_and_length():
    front, body = _split(REPO_RULE.read_text())
    assert "trigger: always_on" in front.splitlines()
    assert any(line.startswith("description:") for line in front.splitlines())
    assert 0 < len(body.split("\n")) <= 20


def test_install_creates_agents_md(tmp_path, capsys):
    ws = _ws(tmp_path)
    assert _run(ws, _rule(tmp_path)) == 0
    agents = ws / "AGENTS.md"
    assert agents.read_text() == _block(DEFAULT_BODY)
    assert str(agents) in capsys.readouterr().out


def test_install_idempotent(tmp_path):
    ws = _ws(tmp_path)
    rule = _rule(tmp_path)
    _run(ws, rule)
    first = (ws / "AGENTS.md").read_bytes()
    assert _run(ws, rule) == 0
    second = (ws / "AGENTS.md").read_bytes()
    assert first == second
    assert second.decode().count(START) == 1


def test_install_into_existing_claude_and_gemini(tmp_path, capsys):
    ws = _ws(tmp_path)
    (ws / "CLAUDE.md").write_text("# Claude\nkeep me\n")
    (ws / "GEMINI.md").write_text("# Gemini\nkeep me too")
    assert _run(ws, _rule(tmp_path)) == 0
    assert not (ws / "AGENTS.md").exists()
    claude = (ws / "CLAUDE.md").read_text()
    gemini = (ws / "GEMINI.md").read_text()
    assert claude.startswith("# Claude\nkeep me\n")
    assert gemini.startswith("# Gemini\nkeep me too")
    assert claude.endswith(_block(DEFAULT_BODY))
    assert gemini.endswith(_block(DEFAULT_BODY))
    out = capsys.readouterr().out
    assert str(ws / "CLAUDE.md") in out and str(ws / "GEMINI.md") in out


def test_install_replaces_existing_block(tmp_path):
    ws = _ws(tmp_path)
    (ws / "AGENTS.md").write_text(f"before\n{START}\nold text\n{END}\nafter\n")
    assert _run(ws, _rule(tmp_path, "new text")) == 0
    expected = f"before\n{START}\nnew text\n{END}\nafter\n"
    assert (ws / "AGENTS.md").read_text() == expected


def test_start_without_end_fails(tmp_path, capsys):
    ws = _ws(tmp_path)
    original = f"x\n{START}\nhalf\n"
    (ws / "AGENTS.md").write_text(original)
    assert _run(ws, _rule(tmp_path)) == 1
    assert (ws / "AGENTS.md").read_text() == original
    assert capsys.readouterr().err


def test_missing_rule_file_fails(tmp_path, capsys):
    ws = _ws(tmp_path)
    assert _run(ws, tmp_path / "nope.md") == 1
    assert capsys.readouterr().err
    assert not (ws / "AGENTS.md").exists()


def test_invalid_utf8_instruction_file_fails(tmp_path, capsys):
    ws = _ws(tmp_path)
    bad = b"\xff\xfe\x00 not utf-8 \x80"
    (ws / "CLAUDE.md").write_bytes(bad)
    assert _run(ws, _rule(tmp_path)) == 1
    assert (ws / "CLAUDE.md").read_bytes() == bad
    assert capsys.readouterr().err.startswith("error:")


def test_invalid_utf8_rule_file_fails(tmp_path, capsys):
    ws = _ws(tmp_path)
    rule = tmp_path / "bad.md"
    rule.write_bytes(b"\xff\xfe\x80")
    assert _run(ws, rule) == 1
    assert capsys.readouterr().err.startswith("error:")
    assert not (ws / "AGENTS.md").exists()


def test_missing_workspace_fails(tmp_path):
    assert _run(tmp_path / "absent", _rule(tmp_path)) == 1


def test_rule_without_frontmatter_uses_whole_text(tmp_path):
    ws = _ws(tmp_path)
    rule = tmp_path / "plain.md"
    rule.write_text("\nplain body\n\n")
    assert _run(ws, rule) == 0
    assert (ws / "AGENTS.md").read_text() == _block("plain body")


def test_default_rule_file_installs(tmp_path):
    ws = _ws(tmp_path)
    assert tracker_rule.main(["install", "--workspace", str(ws)]) == 0
    _, body = _split(REPO_RULE.read_text())
    assert (ws / "AGENTS.md").read_text() == _block(body)


def test_append_adds_newline_when_missing(tmp_path):
    ws = _ws(tmp_path)
    (ws / "AGENTS.md").write_text("no trailing newline")
    _run(ws, _rule(tmp_path, "b"))
    expected = "no trailing newline\n" + _block("b")
    assert (ws / "AGENTS.md").read_text() == expected


def test_no_command_exits_nonzero():
    with pytest.raises(SystemExit) as exc:
        tracker_rule.main([])
    assert exc.value.code != 0


def test_no_command_exits_1():
    with pytest.raises(SystemExit) as exc:
        tracker_rule.main([])
    assert exc.value.code == 1


def test_install_without_workspace_exits_1(capsys):
    with pytest.raises(SystemExit) as exc:
        tracker_rule.main(["install"])
    assert exc.value.code == 1
    assert "--workspace" in capsys.readouterr().err


def test_help_exits_0(capsys):
    with pytest.raises(SystemExit) as exc:
        tracker_rule.main(["--help"])
    assert exc.value.code == 0
    with pytest.raises(SystemExit) as exc:
        tracker_rule.main(["install", "--help"])
    assert exc.value.code == 0
