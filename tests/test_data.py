"""Unit tests for mits.data."""
from __future__ import annotations

import json
from datetime import date, timedelta

from mits.data import (
    archive_completed,
    due_label,
    find_tasks_by_query,
    fuzzy_match,
    generate_report,
    generate_summary,
    generate_summary_json,
    get_mit_limit,
    is_overdue,
    load_config,
    load_data,
    make_task,
    parse_due,
    parse_quick_input,
    process_recurring,
    save_data,
    set_task_done,
    suggest_list,
    update_streak,
)


def test_parse_quick_input_full_syntax():
    res = parse_quick_input("today: fix SSR bug +work-api due:today recur:daily *")
    assert res["title"] == "fix SSR bug"
    assert res["list"] == "today"
    assert res["project"] == "work-api"
    assert res["due"] == str(date.today())
    assert res["recur"] == "daily"
    assert res["is_mit"] is True


def test_parse_quick_input_star_before_recur_and_unicode():
    res = parse_quick_input("ship release ★ recur:weekdays +mits_cli")
    assert res["title"] == "ship release"
    assert res["project"] == "mits_cli"
    assert res["recur"] == "weekdays"
    assert res["is_mit"] is True
    assert res["list"] == "inbox"


def test_parse_quick_input_ignores_invalid_due_and_recur():
    res = parse_quick_input("check due:banana recur:never")
    assert res["due"] is None
    assert res["recur"] is None
    assert "due:banana" in res["title"]


def test_parse_due_variants():
    ref = date(2026, 12, 18)  # Friday
    assert parse_due("today", today=ref) == "2026-12-18"
    assert parse_due("tomorrow", today=ref) == "2026-12-19"
    assert parse_due("tmr", today=ref) == "2026-12-19"
    assert parse_due("+3", today=ref) == "2026-12-21"
    assert parse_due("mon", today=ref) == "2026-12-21"
    assert parse_due("fri", today=ref) == "2026-12-25"  # next Friday, not today
    assert parse_due("2027-01-15", today=ref) == "2027-01-15"
    assert parse_due("none", today=ref) is None
    assert parse_due("nonsense", today=ref) is None


def test_overdue_and_due_label():
    ref = date(2026, 12, 18)
    t_over = make_task("late", due="2026-12-16")
    t_today = make_task("now", due="2026-12-18")
    t_done = make_task("finished", due="2026-12-10")
    set_task_done(t_done, True, today=ref)

    assert is_overdue(t_over, today=ref) is True
    assert is_overdue(t_today, today=ref) is False
    assert is_overdue(t_done, today=ref) is False
    assert "overdue 2d" in due_label(t_over, today=ref)
    assert "due today" in due_label(t_today, today=ref)


def test_atomic_persistence_and_corrupt_recovery(tmp_path, monkeypatch):
    data_file = tmp_path / "data.json"
    cfg_file = tmp_path / "config.json"
    monkeypatch.setenv("MITS_DATA", str(data_file))
    monkeypatch.setenv("MITS_CONFIG", str(cfg_file))

    data = load_data()
    assert data["tasks"] == []
    assert data_file.exists()

    t = make_task("write tests", "today", "mits")
    data["tasks"].append(t)
    save_data(data)

    reloaded = load_data()
    assert len(reloaded["tasks"]) == 1
    assert reloaded["tasks"][0]["title"] == "write tests"
    assert reloaded["tasks"][0]["completed_at"] is None

    # Corrupt file should be backed up and recovered cleanly
    data_file.write_text("{broken json", encoding="utf-8")
    recovered = load_data()
    assert recovered["tasks"] == []
    backups = list(tmp_path.glob("data.corrupt.*.json"))
    assert len(backups) == 1

    # Corrupt config recovers cleanly too
    cfg_file.write_text("not-json", encoding="utf-8")
    cfg = load_config()
    assert cfg["theme"] == "dark"


def test_get_mit_limit_env_handling(monkeypatch):
    monkeypatch.setenv("MITS_MIT_LIMIT", "5")
    assert get_mit_limit() == 5
    monkeypatch.setenv("MITS_MIT_LIMIT", "not-a-number")
    assert get_mit_limit() == 3
    monkeypatch.setenv("MITS_MIT_LIMIT", "0")
    assert get_mit_limit() == 3


def test_process_recurring_advances_due_and_preserves_notes():
    today = date(2026, 12, 18)  # Friday
    yesterday = str(today - timedelta(days=1))

    t_daily = make_task("standup", "today", "work", due=yesterday, recur="daily", notes="check metrics")
    t_daily["created"] = yesterday
    set_task_done(t_daily, True, today=today - timedelta(days=1))

    t_weekly = make_task("sync", "today", "work", due="2026-12-10", recur="weekly", notes="agenda")
    t_weekly["created"] = "2026-12-10"
    set_task_done(t_weekly, True, today=date(2026, 12, 10))

    data = {"tasks": [t_daily, t_weekly], "archive": [], "projects": ["work"]}
    changed = process_recurring(data, today=today)
    assert changed is True
    assert len(data["tasks"]) == 2
    assert len(data["archive"]) == 2

    respawned = {t["title"]: t for t in data["tasks"]}
    assert respawned["standup"]["done"] is False
    assert respawned["standup"]["due"] == str(today)
    assert respawned["standup"]["notes"] == "check metrics"
    assert respawned["sync"]["due"] == str(today + timedelta(days=7))
    assert respawned["sync"]["notes"] == "agenda"


def test_update_streak_increments_and_resets():
    day1 = date(2026, 12, 16)
    day2 = date(2026, 12, 17)
    day4 = date(2026, 12, 19)  # skipped day3

    mit1 = make_task("ship v1", "today")
    mit1["is_mit"] = True
    mit1["created"] = str(day1)
    set_task_done(mit1, True, today=day1)

    data = {"tasks": [mit1], "archive": [], "streaks": {"last_date": "", "count": 0}}
    assert update_streak(data, today=day1) is True
    assert data["streaks"] == {"last_date": str(day1), "count": 1}

    # Day 2: complete another MIT
    mit2 = make_task("ship v2", "today")
    mit2["is_mit"] = True
    mit2["created"] = str(day2)
    set_task_done(mit2, True, today=day2)
    data["tasks"].append(mit2)

    assert update_streak(data, today=day2) is True
    assert data["streaks"] == {"last_date": str(day2), "count": 2}

    # Day 4 (missed day 3): streak resets
    assert update_streak(data, today=day4) is True
    assert data["streaks"]["count"] == 0


def test_archive_and_weekly_report():
    today = date(2026, 12, 18)  # Friday, week starts 2026-12-14
    t_this_week = make_task("done this week", "today", "work")
    t_this_week["is_mit"] = True
    set_task_done(t_this_week, True, today=today)

    t_last_week = make_task("old done", "today", "work")
    set_task_done(t_last_week, True, today=date(2026, 12, 1))

    t_recur = make_task("daily check", "today", recur="daily")
    set_task_done(t_recur, True, today=today)

    t_open = make_task("still open", "inbox")

    data = {
        "tasks": [t_this_week, t_last_week, t_recur, t_open],
        "archive": [],
        "streaks": {"last_date": str(today), "count": 3},
    }

    archived = archive_completed(data, list_filter="today")
    # Recurring done task stays in tasks so it can respawn; 2 non-recurring archived
    assert archived == 2
    assert len(data["archive"]) == 2
    assert any(t["title"] == "daily check" for t in data["tasks"])

    report = generate_report(data, today=today)
    assert "done this week" in report
    assert "daily check" in report
    assert "old done" not in report
    assert "still open" in report
    assert "MITs completed this week: ★ 1" in report


def test_fuzzy_match_and_find_tasks():
    ok_exact, s_exact = fuzzy_match("ssr", "ssr")
    ok_sub, s_sub = fuzzy_match("ssr", "fix SSR bug")
    ok_fuzzy, s_fuzzy = fuzzy_match("fsb", "fix SSR bug")
    ok_no, _ = fuzzy_match("xyz", "fix SSR bug")

    assert ok_exact and ok_sub and ok_fuzzy and not ok_no
    assert s_exact > s_sub > s_fuzzy

    tasks = [
        make_task("fix SSR bug", "today", "work"),
        make_task("write documentation", "inbox", "docs"),
    ]
    assert find_tasks_by_query(tasks, tasks[0]["id"]) == [tasks[0]]
    assert find_tasks_by_query(tasks, "fsb")[0]["title"] == "fix SSR bug"


def test_summary_and_suggest():
    today = date(2026, 12, 18)
    t1 = make_task("main goal", "today", "core", due="2026-12-17")
    t1["is_mit"] = True
    data = {"tasks": [t1], "streaks": {"last_date": str(today), "count": 2}}

    txt = generate_summary(data, today=today)
    assert "main goal" in txt
    assert "overdue: !1" in txt
    assert "🔥2d" in txt

    parsed = json.loads(generate_summary_json(data, today=today))
    assert parsed["mit_count"] == 1
    assert parsed["overdue_count"] == 1
    assert parsed["streak"] == 2

    assert suggest_list("tody") == "today"
    assert suggest_list("zzz") is None
