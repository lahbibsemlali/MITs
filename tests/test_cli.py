"""CLI tests for mits.cli."""
from __future__ import annotations

import json

import pytest

from mits.cli import main
from mits.data import load_data


def _run_cli(argv: list[str], capsys) -> tuple[int, str, str]:
    with pytest.raises(SystemExit) as exc:
        main(argv)
    captured = capsys.readouterr()
    return int(exc.value.code), captured.out, captured.err


def test_cli_add_ls_mit_done_flow(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("MITS_DATA", str(tmp_path / "data.json"))
    monkeypatch.setenv("MITS_CONFIG", str(tmp_path / "config.json"))

    # Add to inbox with hyphenated project
    code, out, err = _run_cli(["fix auth bug +work-api due:tomorrow"], capsys)
    assert code == 0
    assert "added to inbox" in out
    assert "+work-api" in out

    # Add directly to today as MIT
    code, out, _ = _run_cli(["today", "ship release *"], capsys)
    assert code == 0
    assert "added to today" in out
    assert "★" in out

    # List as JSON
    code, out, _ = _run_cli(["ls", "--json"], capsys)
    assert code == 0
    tasks = json.loads(out)
    assert len(tasks) == 2

    # List filtered by project
    code, out, _ = _run_cli(["ls", "+work-api", "--json"], capsys)
    assert code == 0
    proj_tasks = json.loads(out)
    assert len(proj_tasks) == 1
    assert proj_tasks[0]["title"] == "fix auth bug"

    # Toggle MIT via CLI (moves to today)
    code, out, _ = _run_cli(["mit", "auth bug"], capsys)
    assert code == 0
    assert "★ MIT (2/3)" in out
    assert "moved to today" in out

    # Mark done via CLI (fuzzy query)
    code, out, _ = _run_cli(["done", "ship rel"], capsys)
    assert code == 0
    assert "✓ done: ship release" in out

    # Verify persisted state
    data = load_data()
    by_title = {t["title"]: t for t in data["tasks"]}
    assert by_title["ship release"]["done"] is True
    assert by_title["ship release"]["is_mit"] is True
    assert by_title["ship release"]["completed_at"] is not None
    assert by_title["fix auth bug"]["is_mit"] is True
    assert by_title["fix auth bug"]["list"] == "today"


def test_cli_summary_json_and_report(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("MITS_DATA", str(tmp_path / "data.json"))
    monkeypatch.setenv("MITS_CONFIG", str(tmp_path / "config.json"))

    _run_cli(["today", "finish audit *"], capsys)

    code, out, _ = _run_cli(["--summary", "--json"], capsys)
    assert code == 0
    summary = json.loads(out)
    assert summary["mit_count"] == 1
    assert summary["today_count"] == 1

    code, out, _ = _run_cli(["--report"], capsys)
    assert code == 0
    assert "MITs report" in out
    assert "finish audit" in out


def test_cli_error_cases(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("MITS_DATA", str(tmp_path / "data.json"))
    monkeypatch.setenv("MITS_CONFIG", str(tmp_path / "config.json"))

    # Typo in list name
    code, _, err = _run_cli(["tody", "something"], capsys)
    assert code == 2
    assert "did you mean 'today'?" in err

    # List without title
    code, _, err = _run_cli(["today"], capsys)
    assert code == 2
    assert "no task title" in err

    # Done with no match
    code, _, err = _run_cli(["done", "nonexistent"], capsys)
    assert code == 1
    assert "no open task matching" in err

    # Enforce MIT limit via CLI
    monkeypatch.setenv("MITS_MIT_LIMIT", "1")
    _run_cli(["today", "first mit *"], capsys)
    code, out, err = _run_cli(["today", "second mit *"], capsys)
    assert code == 0
    assert "limit of 1 MITs reached" in err
    data = load_data()
    assert sum(1 for t in data["tasks"] if t["is_mit"]) == 1
