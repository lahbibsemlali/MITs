"""Headless TUI integration tests using Textual's Pilot."""
from __future__ import annotations

from textual.widgets import ListView, Static

from mits.app import ForgeApp
from mits.data import load_data, make_task, save_data
from mits.widgets.detail_panel import DetailPanel
from mits.widgets.sidebar import CompactNav, Sidebar


def _seed(tmp_path, monkeypatch, tasks=None, projects=None):
    monkeypatch.setenv("MITS_DATA", str(tmp_path / "data.json"))
    monkeypatch.setenv("MITS_CONFIG", str(tmp_path / "config.json"))
    data = {
        "tasks": tasks or [],
        "archive": [],
        "projects": projects or [],
        "streaks": {"last_date": "", "count": 0},
        "onboarding": {"first_task_added": bool(tasks), "first_mit_set": False},
    }
    save_data(data)


async def test_tui_add_markup_title_and_toggle_done_updates_streak(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)

    app = ForgeApp()
    async with app.run_test(size=(120, 36)) as pilot:
        # Add task containing Rich markup characters and MIT star
        await pilot.press("a")
        await pilot.pause()
        inp = app.screen.query_one("#inp_quick")
        inp.value = "fix [wip] [/] crash today: *"
        await pilot.press("enter")
        await pilot.pause()

        assert len(app.data["tasks"]) == 1
        t = app.data["tasks"][0]
        assert t["title"] == "fix [wip] [/] crash"
        assert t["is_mit"] is True
        assert t["list"] == "today"

        # Mark done — preserves is_mit, sets completed_at, increments streak
        await pilot.press("space")
        await pilot.pause()

        t = app.data["tasks"][0]
        assert t["done"] is True
        assert t["is_mit"] is True
        assert t["completed_at"] is not None
        assert app.data["streaks"]["count"] == 1


async def test_tui_edit_modal_enforces_mit_limit(tmp_path, monkeypatch):
    monkeypatch.setenv("MITS_MIT_LIMIT", "1")
    t1 = make_task("first mit", "today")
    t1["is_mit"] = True
    t2 = make_task("second task", "today")
    _seed(tmp_path, monkeypatch, tasks=[t1, t2])

    app = ForgeApp()
    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.pause()
        # Move to second task and try starring via EditTaskModal
        await pilot.press("j")
        await pilot.press("e")
        await pilot.pause()

        inp = app.screen.query_one("#inp_quick")
        inp.value = "second task today: *"
        await pilot.press("enter")
        await pilot.pause()

        reloaded = {t["title"]: t for t in load_data()["tasks"]}
        assert reloaded["first mit"]["is_mit"] is True
        assert reloaded["second task"]["is_mit"] is False


async def test_tui_project_drilldown_and_delete_clears_tags(tmp_path, monkeypatch):
    t1 = make_task("api endpoint", "today", "work-api")
    t2 = make_task("other task", "inbox", "")
    _seed(tmp_path, monkeypatch, tasks=[t1, t2], projects=["work-api"])

    app = ForgeApp()
    async with app.run_test(size=(120, 36)) as pilot:
        # Switch to Projects view (key 4)
        await pilot.press("4")
        await pilot.pause()
        assert app.current_view == "projects"

        # Drill into work-api with Enter
        await pilot.press("enter")
        await pilot.pause()
        assert app.current_view == "project:work-api"

        lv = app.query_one("#task_list", ListView)
        assert len(lv.children) == 1

        # Add a task while inside project drill-down → auto-tagged +work-api
        await pilot.press("a")
        await pilot.pause()
        app.screen.query_one("#inp_quick").value = "write docs"
        await pilot.press("enter")
        await pilot.pause()

        reloaded = load_data()
        assert sum(1 for t in reloaded["tasks"] if t["project"] == "work-api") == 2

        # Go back to Projects with h
        await pilot.press("h")
        await pilot.pause()
        assert app.current_view == "projects"

        # Delete project & confirm → clears task["project"] on all tasks
        await pilot.press("D")
        await pilot.pause()
        await pilot.press("y")
        await pilot.pause()

        reloaded = load_data()
        assert reloaded["projects"] == []
        assert all(t["project"] == "" for t in reloaded["tasks"])


async def test_tui_reorder_hide_done_archive_and_undo(tmp_path, monkeypatch):
    t1 = make_task("alpha", "today")
    t2 = make_task("beta", "today")
    t3 = make_task("gamma", "today")
    _seed(tmp_path, monkeypatch, tasks=[t1, t2, t3])

    app = ForgeApp()
    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.pause()
        # Move alpha down one spot with J
        await pilot.press("J")
        await pilot.pause()
        titles = [t["title"] for t in app.data["tasks"]]
        assert titles == ["beta", "alpha", "gamma"]

        # Mark alpha done, toggle hide-done (x), then show again
        await pilot.press("space")
        await pilot.pause()
        await pilot.press("x")
        await pilot.pause()
        assert app._hide_done is True
        lv = app.query_one("#task_list", ListView)
        assert len(lv.children) == 2

        await pilot.press("x")
        await pilot.pause()
        assert app._hide_done is False

        # Archive completed task with c, then undo with u
        await pilot.press("c")
        await pilot.pause()
        assert len(app.data["tasks"]) == 2
        assert len(app.data["archive"]) == 1

        await pilot.press("u")
        await pilot.pause()
        assert len(app.data["tasks"]) == 3
        assert len(app.data["archive"]) == 0


async def test_tui_global_fuzzy_search_matches_notes(tmp_path, monkeypatch):
    t1 = make_task("deploy service", "inbox", "infra", notes="remember kubernetes secret rotation")
    t2 = make_task("buy groceries", "someday")
    _seed(tmp_path, monkeypatch, tasks=[t1, t2], projects=["infra"])

    app = ForgeApp()
    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.press("slash")
        await pilot.pause()
        app.screen.query_one("#search_input").value = "kubernetes"
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()

        assert app.current_view == "inbox"
        assert app._selected_task()["title"] == "deploy service"


async def test_tui_weekly_review_post_done_does_not_crash(tmp_path, monkeypatch):
    t1 = make_task("review me", "inbox")
    _seed(tmp_path, monkeypatch, tasks=[t1])

    app = ForgeApp()
    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.press("W")
        await pilot.pause()
        # Move task to today
        await pilot.press("t")
        await pilot.pause()
        # Now review is on summary screen — pressing 'k' should close cleanly, not raise IndexError
        await pilot.press("k")
        await pilot.pause()

        assert app.data["tasks"][0]["list"] == "today"


async def test_tui_detail_panel_toggle_and_theme_cycle(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch, tasks=[make_task("focus", "today")])

    app = ForgeApp()
    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.pause()
        dp = app.query_one(DetailPanel)
        assert dp.display is True

        await pilot.press("v")
        await pilot.pause()
        assert dp.display is False

        await pilot.press("t")
        await pilot.pause()
        assert app.theme == "gruvbox"


async def test_tui_responsive_breakpoints_and_keybind_fit(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch, tasks=[make_task("long task title " * 6, "today", "work")])

    app = ForgeApp()
    async with app.run_test(size=(120, 32)) as pilot:
        await pilot.pause()
        sb = app.query_one(Sidebar)
        cnav = app.query_one(CompactNav)
        dp = app.query_one(DetailPanel)

        # Wide layout (>=108): Sidebar + TaskPanel + DetailPanel
        assert sb.display is True
        assert cnav.display is False
        assert dp.display is True
        assert sb.query_one("#sb_logo", Static).display is True

        # Medium layout (72..107): Sidebar + TaskPanel, DetailPanel auto-hidden
        await pilot.resize_terminal(88, 24)
        await pilot.pause()
        assert sb.display is True
        assert cnav.display is False
        assert dp.display is False
        assert len(str(app.query_one("#keybind_bar", Static).render())) <= 88

        # Compact + short layout (<72 cols, <22 rows): CompactNav replaces Sidebar
        await pilot.resize_terminal(56, 18)
        await pilot.pause()
        assert sb.display is False
        assert cnav.display is True
        assert dp.display is False
        assert app.focus_area == "tasklist"
        assert len(str(app.query_one("#keybind_bar", Static).render())) <= 56

        # Modals fit cleanly inside narrow 56x18 terminal
        await pilot.press("a")
        await pilot.pause()
        dialog = app.screen.query_one("#dialog")
        assert dialog.region.width <= 56
        await pilot.press("escape")
        await pilot.pause()

        # Short medium layout hides sidebar logo so nav + projects fit
        await pilot.resize_terminal(80, 18)
        await pilot.pause()
        assert sb.display is True
        assert sb.query_one("#sb_logo", Static).display is False


async def test_tui_sidebar_arrow_keys(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)  # empty -> starts in sidebar

    app = ForgeApp()
    async with app.run_test(size=(120, 32)) as pilot:
        await pilot.pause()
        assert app.focus_area == "sidebar"
        await pilot.press("down", "right")
        await pilot.pause()
        assert app.current_view == "inbox"
        assert app.focus_area == "tasklist"
        await pilot.press("left")
        await pilot.pause()
        assert app.focus_area == "sidebar"

