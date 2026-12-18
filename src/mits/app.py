"""app.py — ForgeApp: full UX system with focus, j/k, project drill-down, reordering & feedback"""
from __future__ import annotations

import copy
from datetime import date

from rich.markup import escape
from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.reactive import reactive
from textual.widgets import ContentSwitcher, ListView, Static

from mits.data import (
    active_mit_count,
    archive_completed,
    get_mit_limit,
    is_overdue,
    load_config,
    load_data,
    make_task,
    process_recurring,
    save_config,
    save_data,
    set_task_done,
    update_streak,
)
from mits.help_text import build_help_text
from mits.themes import THEMES, get_next_theme
from mits.widgets.detail_panel import DetailPanel
from mits.widgets.modals import (
    AddTaskModal,
    ConfirmModal,
    EditTaskModal,
    GlobalSearchModal,
    HelpModal,
    NoteModal,
    ProjectAddModal,
    ReviewScreen,
)
from mits.widgets.project_panel import ProjectPanel, ProjectRow
from mits.widgets.sidebar import VIEWS, CompactNav, Sidebar
from mits.widgets.task_panel import TaskPanel, TaskRow

_COMPACT_WIDTH = 72
_WIDE_WIDTH    = 108
_SHORT_HEIGHT  = 22


# ── Responsive context-sensitive keybinding bar ──────────────────────────────

KB_ITEMS: dict[str, list[tuple[str, str]]] = {
    "sidebar": [
        ("j/k", " move"), ("o", " open"), ("a", "dd"), ("/", " search"),
        ("?", " help"), ("q", "uit"), ("v", " details"), ("^j/k", " tasks↔"),
    ],
    "tasklist": [
        ("a", "dd"), ("space", " done"), ("m", "it★"), ("e", "dit"),
        ("D", "el"), ("/", " search"), ("u", "ndo"), ("n", "otes"),
        ("J/K", " order"), ("x", " done"), ("c", " archive"), ("h", " back"),
        ("?", " help"),
    ],
    "tasklist_mit_full": [
        ("a", "dd"), ("space", " done"), ("m", " unset★"), ("e", "dit"),
        ("D", "el"), ("/", " search"), ("u", "ndo"), ("n", "otes"),
        ("J/K", " order"), ("x", " done"), ("c", " archive"), ("h", " back"),
        ("?", " help"),
    ],
    "tasklist_empty": [
        ("a", "dd task"), ("/", " search"), ("x", " done"),
        ("h", " back"), ("?", " help"), ("q", "uit"),
    ],
    "projects": [
        ("Enter", " open"), ("N", "ew"), ("D", "el"),
        ("/", " search"), ("h", " back"), ("?", " help"), ("q", "uit"),
    ],
}


def _fit_kb(bindings: list[tuple[str, str]], max_width: int) -> str:
    """Render as many keybinding hints as fit cleanly inside max_width."""
    budget = max(20, max_width - 2)
    parts: list[str] = []
    used = 0
    for key, label in bindings:
        plain_len = len(key) + 2 + len(label)  # "[key]label"
        sep = 2 if parts else 0
        if used + sep + plain_len > budget:
            continue
        parts.append(f"[$accent]\\[{key}][/][dim]{label}[/]")
        used += sep + plain_len
    return "  ".join(parts)


class ForgeApp(App):
    CSS = """
    Screen {
        layout: vertical;
        background: $background;
    }
    #main_row {
        height: 1fr;
    }
    ContentSwitcher {
        width: 2fr;
        height: 100%;
    }
    ListView {
        background: $background;
        border: none;
    }
    /* Unfocused highlight — subtle */
    ListView > ListItem.--highlight {
        background: $boost;
    }
    /* Focused highlight — clear active row */
    ListView:focus > ListItem.--highlight {
        background: $primary;
    }
    #status_divider {
        height: 1;
        color: $primary;
        background: $background;
    }
    #status_bar {
        height: 1;
        color: $text-muted;
        background: $background;
        padding: 0 1;
        text-wrap: nowrap;
        text-overflow: ellipsis;
        overflow-x: hidden;
    }
    #keybind_bar {
        height: 1;
        background: $background;
        padding: 0 1;
        text-wrap: nowrap;
        overflow-x: hidden;
    }
    """
    TITLE = "MITs"

    # All bindings hidden — context bar replaces the footer
    BINDINGS = [
        Binding("q",             "quit",           show=False),
        Binding("question_mark", "show_help",      show=False),
        Binding("1",             "view_today",     show=False),
        Binding("2",             "view_inbox",     show=False),
        Binding("3",             "view_someday",   show=False),
        Binding("4",             "view_projects",  show=False),
        Binding("t",             "cycle_theme",    show=False),
        Binding("W",             "weekly_review",  show=False),
        Binding("v",             "toggle_details", show=False),
    ]

    current_view: reactive[str] = reactive("today")
    focus_area:   reactive[str] = reactive("sidebar")

    def __init__(self) -> None:
        super().__init__()
        self.data    = load_data()
        self.config  = load_config()
        self.history: list[dict] = []

        self._status_msg: str                = ""
        self._status_timer                   = None
        self._sidebar_index: int             = 0
        self._pending_delete_id: str | None  = None
        self._pending_delete_timer           = None
        self._pending_f: bool                = False
        self._f_timer                        = None
        self._hide_done: bool                = bool(self.config.get("hide_done", False))
        self._detail_override: bool | None   = None  # None = responsive auto
        self._compact_mode: bool             = False

        # Run startup logic
        changed = process_recurring(self.data)
        if update_streak(self.data):
            changed = True
        if changed:
            save_data(self.data)

    # ── Compose ───────────────────────────────────────────────────────────────

    def compose(self) -> ComposeResult:
        yield CompactNav(id="compact_nav")
        with Horizontal(id="main_row"):
            yield Sidebar(self.data.get("projects", []))
            with ContentSwitcher(initial="task-panel"):
                yield TaskPanel(id="task-panel")
                yield ProjectPanel(id="project-panel")
            yield DetailPanel(id="detail-panel")
        yield Static("", id="status_divider")
        yield Static("", id="status_bar")
        yield Static("", id="keybind_bar")

    def on_mount(self) -> None:
        saved = self.config.get("theme", "dark")
        if saved in THEMES:
            self.register_theme(THEMES[saved])
            self.theme = saved

        self._apply_responsive_layout()
        self._refresh()

        today_tasks = [
            t for t in self.data["tasks"]
            if t["list"] == "today" and not t["done"]
        ]
        if today_tasks or self._compact_mode:
            self._enter_tasklist()
        else:
            self._enter_sidebar()

    def on_resize(self, event) -> None:
        w, h = event.size.width, event.size.height
        self._apply_responsive_layout(w, h)
        self._refresh_bars(width=w)

    def _apply_responsive_layout(
        self,
        width: int | None = None,
        height: int | None = None,
    ) -> None:
        """Adapt sidebar, compact top bar, logo, and detail panel to terminal size."""
        w = width if width is not None else self.size.width
        h = height if height is not None else self.size.height
        compact = w < _COMPACT_WIDTH
        medium  = _COMPACT_WIDTH <= w < _WIDE_WIDTH
        short   = h < _SHORT_HEIGHT

        self._compact_mode = compact

        try:
            sb = self.query_one(Sidebar)
            cnav = self.query_one(CompactNav)
            dp = self.query_one(DetailPanel)
        except Exception:
            return

        sb.display = not compact
        cnav.display = compact
        sb.set_class(medium, "--medium")
        sb.set_short_mode(short)

        if self._detail_override is not None:
            dp.display = self._detail_override
        else:
            dp.display = w >= _WIDE_WIDTH

        if compact and self.focus_area == "sidebar":
            self._enter_tasklist()

    def on_descendant_focus(self, event) -> None:
        """Keep focus_area in sync when user clicks directly into task or project list."""
        widget_id = getattr(event.widget, "id", None)
        if widget_id in ("task_list", "proj_list") and self.focus_area != "tasklist":
            self.focus_area = "tasklist"
            try:
                self.query_one(Sidebar).remove_class("--active")
            except Exception:
                pass
            self._render_sidebar()
            self._update_keybind_bar()

    def action_toggle_details(self) -> None:
        try:
            dp = self.query_one(DetailPanel)
        except Exception:
            return
        new_state = not dp.display
        self._detail_override = new_state
        dp.display = new_state
        self._set_status("details shown" if new_state else "details hidden")

    # ── Focus system ──────────────────────────────────────────────────────────

    def _active_project_filter(self) -> str | None:
        if self.current_view.startswith("project:"):
            return self.current_view.split(":", 1)[1]
        return None

    def _enter_sidebar(self) -> None:
        if self._compact_mode:
            self._enter_tasklist()
            return
        self.focus_area = "sidebar"
        if self.current_view in VIEWS:
            self._sidebar_index = VIEWS.index(self.current_view)
        elif self.current_view.startswith("project:"):
            self._sidebar_index = VIEWS.index("projects")
        self.query_one(Sidebar).add_class("--active")
        self.screen.set_focus(None)
        self._render_sidebar()
        self._update_keybind_bar()

    def _enter_tasklist(self) -> None:
        self.focus_area = "tasklist"
        self.query_one(Sidebar).remove_class("--active")
        lv_id = "#proj_list" if self.current_view == "projects" else "#task_list"
        try:
            lv = self.query_one(lv_id, ListView)
            lv.focus()
            if lv.index is None and len(lv.children) > 0:
                lv.index = 0
        except Exception:
            pass
        self._render_sidebar()
        self._update_keybind_bar()

    def _sidebar_move(self, delta: int) -> None:
        self._sidebar_index = max(0, min(len(VIEWS) - 1, self._sidebar_index + delta))
        self._render_sidebar()

    def _sidebar_activate(self) -> None:
        """Open sidebar-selected view and move focus to tasklist."""
        view = VIEWS[self._sidebar_index]
        if self.current_view != view:
            self.current_view = view
            self._refresh(preserve_cursor=False)
        self._enter_tasklist()

    def _render_sidebar(self) -> None:
        sb = self.query_one(Sidebar)
        sb.render_nav(
            self.current_view,
            self._sidebar_index,
            self.focus_area == "sidebar",
        )
        try:
            self.query_one(CompactNav).render_tabs(
                self.current_view,
                sb._counts,
                sb._overdue,
            )
        except Exception:
            pass

    @on(Sidebar.ViewClicked)
    def on_sidebar_view_clicked(self, event: Sidebar.ViewClicked) -> None:
        if event.view_key in VIEWS:
            self.current_view = event.view_key
            self._sidebar_index = VIEWS.index(event.view_key)
            self._refresh(preserve_cursor=False)
            self._enter_tasklist()

    # ── Snapshot / undo ───────────────────────────────────────────────────────

    def _snapshot(self) -> None:
        self.history.append(copy.deepcopy(self.data))
        if len(self.history) > 20:
            self.history.pop(0)

    # ── Status bar ────────────────────────────────────────────────────────────

    def _set_status(self, msg: str) -> None:
        self._status_msg = msg
        if self._status_timer:
            self._status_timer.stop()
        self._status_timer = self.set_timer(2.5, self._clear_status)
        self._refresh_bars()

    def _clear_status(self) -> None:
        self._status_msg   = ""
        self._status_timer = None
        self._refresh_bars()

    def _cancel_f_pending(self) -> None:
        """Clear double-tap `f` state (used for `ff` → search)."""
        self._pending_f = False
        if self._f_timer:
            self._f_timer.stop()
            self._f_timer = None

    # ── Data helpers ──────────────────────────────────────────────────────────

    def _tasks_for_view(self) -> tuple[list[dict], str]:
        v  = self.current_view
        ts = self.data["tasks"]
        wd = date.today().strftime("%A, %B %d")
        if v == "today":
            return ([t for t in ts if t["list"] == "today"],
                    f"[bold]TODAY[/]  [dim]— {wd}[/]")
        if v == "inbox":
            return ([t for t in ts if t["list"] == "inbox"],
                    "[bold]INBOX[/]  [dim]— capture everything, sort later[/]")
        if v == "someday":
            return ([t for t in ts if t["list"] == "someday"],
                    "[bold]SOMEDAY[/]  [dim]— ideas & future tasks[/]")
        if v.startswith("project:"):
            pname = v.split(":", 1)[1]
            return (
                [t for t in ts if t.get("project") == pname],
                f"[bold]#{escape(pname)}[/]  [dim]— project tasks  (h/Esc back)[/]",
            )
        return [], ""

    def _active_mit_count(self) -> int:
        return active_mit_count(self.data)

    # ── Refresh — preserves cursor position ───────────────────────────────────

    def _refresh(self, preserve_cursor: bool = True) -> None:
        saved_index: int | None = None
        saved_task_id: str | None = None
        if preserve_cursor and self.focus_area == "tasklist":
            try:
                lv_id = "#proj_list" if self.current_view == "projects" else "#task_list"
                lv = self.query_one(lv_id, ListView)
                saved_index = lv.index
                if lv_id == "#task_list" and saved_index is not None and saved_index < len(lv.children):
                    child = lv.children[saved_index]
                    saved_task_id = getattr(child, "task_data", {}).get("id")
            except Exception:
                pass

        switcher = self.query_one(ContentSwitcher)
        if self.current_view == "projects":
            switcher.current = "project-panel"
            n_items = self.query_one(ProjectPanel).load(self.data)
        else:
            switcher.current = "task-panel"
            tasks, title     = self._tasks_for_view()
            is_project_view  = self.current_view.startswith("project:")
            n_items = self.query_one(TaskPanel).load(
                tasks,
                title,
                hide_done=self._hide_done,
                show_list=is_project_view,
                active_mits_global=self._active_mit_count(),
            )

            # First-launch onboarding hint (only when view genuinely has 0 tasks)
            if not tasks:
                ob = self.data.get("onboarding", {})
                if is_project_view:
                    hint = "  no tasks in this project yet.  \\[a] to add one."
                elif not ob.get("first_task_added"):
                    hint = "  no tasks yet.\n\n  \\[a] add your first task\n  \\[?] see all keybindings"
                elif not ob.get("first_mit_set"):
                    hint = "  nothing here.\n\n  tip: press \\[m] on a task to mark it as a Most Important Task"
                else:
                    hint = "  nothing here.  \\[a] to add a task."
                try:
                    self.query_one("#empty_hint", Static).update(hint)
                except Exception:
                    pass

        if self.focus_area == "tasklist":
            try:
                lv_id = "#proj_list" if self.current_view == "projects" else "#task_list"
                lv    = self.query_one(lv_id, ListView)

                def restore() -> None:
                    try:
                        if n_items == 0:
                            lv.index = None
                        else:
                            target_idx = None
                            if saved_task_id and self.current_view != "projects":
                                for i, child in enumerate(lv.children):
                                    if getattr(child, "task_data", {}).get("id") == saved_task_id:
                                        target_idx = i
                                        break

                            if target_idx is not None:
                                lv.index = target_idx
                            elif saved_index is not None:
                                lv.index = min(saved_index, n_items - 1)
                            elif lv.index is None:
                                lv.index = 0
                    except Exception:
                        pass

                    self._update_detail_panel()

                self.call_after_refresh(restore)
            except Exception:
                pass

        # ── Sidebar counts ───────────────────────────────────────────────────
        ts      = self.data["tasks"]
        overdue = sum(1 for t in ts if is_overdue(t))
        sb      = self.query_one(Sidebar)
        sb.set_projects(self.data.get("projects", []))
        sb.update_counts(
            today    = sum(1 for t in ts if t["list"] == "today"   and not t["done"]),
            inbox    = sum(1 for t in ts if t["list"] == "inbox"   and not t["done"]),
            someday  = sum(1 for t in ts if t["list"] == "someday" and not t["done"]),
            projects = len(self.data.get("projects", [])),
            overdue  = overdue,
            project_counts = {
                p: sum(
                    1 for t in ts
                    if t.get("project") == p and not t.get("done")
                )
                for p in self.data.get("projects", [])
            },
        )

        today_str  = str(date.today())
        today_all  = [t for t in ts if t["list"] == "today"]
        today_done = sum(1 for t in today_all if t["done"])
        mits       = [
            t for t in ts
            if t["is_mit"] and (not t["done"] or t.get("completed_at") == today_str)
        ]
        mits_done  = sum(1 for t in mits if t["done"])
        streak     = self.data.get("streaks", {}).get("count", 0)
        sb.update_stats(today_done, len(today_all), mits_done, len(mits), streak)

        self._render_sidebar()
        self._refresh_bars()

    @on(ListView.Highlighted)
    def on_list_highlighted(self, event: ListView.Highlighted) -> None:
        """Triggered when task or project selection changes."""
        self._update_detail_panel()

    def _update_detail_panel(self) -> None:
        try:
            dp = self.query_one(DetailPanel)
        except Exception:
            return

        lv_id = "#proj_list" if self.current_view == "projects" else "#task_list"
        try:
            lv = self.query_one(lv_id, ListView)
            if lv.index is None or not lv.children or lv.index >= len(lv.children):
                dp.clear()
                return
            child = lv.children[lv.index]
        except Exception:
            dp.clear()
            return

        if self.current_view == "projects":
            name = getattr(child, "proj_name", None)
            p_tasks = [t for t in self.data.get("tasks", []) if t.get("project") == name]
            dp.show_project(name, p_tasks)
        else:
            task_data = getattr(child, "task_data", {})
            dp.show_task(task_data)

    def _refresh_bars(self, width: int | None = None) -> None:
        ts      = self.data["tasks"]
        total   = len(ts)
        done    = sum(1 for t in ts if t["done"])
        mit_act = self._active_mit_count()
        limit   = get_mit_limit()
        overdue = sum(1 for t in ts if is_overdue(t))
        streak  = self.data.get("streaks", {}).get("count", 0)

        parts = [f"tasks:{total}", f"done:{done}", f"MITs:{mit_act}/{limit}"]
        if streak > 0:
            parts.append(f"🔥{streak}d")
        if overdue > 0:
            parts.append(f"[$error]!{overdue} overdue[/]")
        if self._hide_done:
            parts.append("done:hidden")

        stats_line = "[dim]  " + "  ".join(parts) + "[/]"
        display = f"  [$accent]{self._status_msg}[/]" if self._status_msg else stats_line

        cols = width if width is not None else self.size.width
        self.query_one("#status_divider", Static).update("─" * cols)
        self.query_one("#status_bar",     Static).update(display)
        self._update_keybind_bar(width=cols)

    def _update_keybind_bar(self, width: int | None = None) -> None:
        if self.focus_area == "sidebar":
            key = "sidebar"
        elif self.current_view == "projects":
            key = "projects"
        else:
            tasks, _ = self._tasks_for_view()
            visible = [t for t in tasks if not (self._hide_done and t["done"])]
            if not visible:
                key = "tasklist_empty"
            elif self._active_mit_count() >= get_mit_limit():
                key = "tasklist_mit_full"
            else:
                key = "tasklist"

        cols = width if width is not None else self.size.width
        self.query_one("#keybind_bar", Static).update(
            _fit_kb(KB_ITEMS[key], cols)
        )

    # ── Selected item helpers ─────────────────────────────────────────────────

    def _selected_task(self) -> dict | None:
        if self.current_view == "projects":
            return None
        try:
            lv    = self.query_one("#task_list", ListView)
            child = lv.highlighted_child
            return child.task_data if isinstance(child, TaskRow) else None
        except Exception:
            return None

    def _selected_project(self) -> str | None:
        try:
            lv    = self.query_one("#proj_list", ListView)
            child = lv.highlighted_child
            return child.proj_name if isinstance(child, ProjectRow) else None
        except Exception:
            return None

    # ── Master key handler ────────────────────────────────────────────────────

    def on_key(self, event) -> None:  # noqa: C901
        if len(self.screen_stack) > 1:
            return

        key  = event.key
        char = event.character or ""

        if key == "slash":
            self.action_global_search()
            event.stop()
            return

        # ── ff → global search (double-tap f, vim-style) ─────────────────────
        if self._pending_f:
            if char == "f":
                self._cancel_f_pending()
                self.action_global_search()
                event.stop()
                return
            self._cancel_f_pending()

        if key == "ctrl+j":
            if self.focus_area == "sidebar":
                self._enter_tasklist()
            else:
                self._list_move(+1)
            event.stop()
            return
        if key == "ctrl+k":
            if self.focus_area == "tasklist":
                self._enter_sidebar()
            else:
                self._sidebar_move(-1)
            event.stop()
            return

        if char == "f" and self.focus_area in ("sidebar", "tasklist"):
            self._pending_f = True
            self._f_timer = self.set_timer(0.4, self._cancel_f_pending)
            event.stop()
            return

        # ── Cancel pending delete on any key that isn't D ────────────────────
        if self._pending_delete_id and char != "D":
            self._cancel_pending_delete()

        # ── SIDEBAR ───────────────────────────────────────────────────────────
        if self.focus_area == "sidebar":
            if key in ("j", "down"):
                self._sidebar_move(+1); event.stop(); return
            if key in ("k", "up"):
                self._sidebar_move(-1); event.stop(); return
            if key in ("enter", "l", "right") or char == "o":
                self._sidebar_activate(); event.stop(); return
            if key == "tab":
                self._enter_tasklist(); event.stop(); return
            if char == "a":
                self._do_add_task(); event.stop(); return
            if char == "N" and self.current_view == "projects":
                self._do_add_project(); event.stop(); return
            return

        # ── TASKLIST / PROJECTS ───────────────────────────────────────────────
        if key == "j":
            self._list_move(+1); event.stop(); return
        if key == "k":
            self._list_move(-1); event.stop(); return
        if key in ("h", "left", "escape"):
            if self.current_view.startswith("project:"):
                self._exit_project_view()
            else:
                self._enter_sidebar()
            event.stop()
            return
        if key == "tab":
            if not self._compact_mode:
                self._enter_sidebar()
            event.stop()
            return

        # Task-specific actions (Today / Inbox / Someday / Project drill-down)
        if self.current_view != "projects":
            if key == "space":
                self._do_toggle_done(); event.stop(); return
            if char == "m":
                self._do_toggle_mit(); event.stop(); return
            if char == "D":
                self._do_delete_task(); event.stop(); return
            if char == "e":
                self._do_edit_task(); event.stop(); return
            if char == "n":
                self._do_edit_notes(); event.stop(); return
            if char == "u":
                self._do_undo(); event.stop(); return
            if char == "a":
                self._do_add_task(); event.stop(); return
            if char == "M":
                self._do_move("today"); event.stop(); return
            if char == "i":
                self._do_move("inbox"); event.stop(); return
            if char == "s":
                self._do_move("someday"); event.stop(); return
            if char == "J":
                self._do_reorder(+1); event.stop(); return
            if char == "K":
                self._do_reorder(-1); event.stop(); return
            if char == "x":
                self._do_toggle_hide_done(); event.stop(); return
            if char == "c":
                self._do_archive_done(); event.stop(); return

        # Project-view actions
        if self.current_view == "projects":
            if key in ("enter", "l", "right") or char == "o":
                self._open_selected_project(); event.stop(); return
            if char == "N":
                self._do_add_project(); event.stop(); return
            if char == "D":
                self._do_delete_project(); event.stop(); return
            if char == "u":
                self._do_undo(); event.stop(); return

    def _list_move(self, delta: int) -> None:
        lv_id = "#proj_list" if self.current_view == "projects" else "#task_list"
        try:
            lv = self.query_one(lv_id, ListView)
            if not lv.children:
                return
            if lv.index is None:
                lv.index = 0
                return
            if delta > 0:
                lv.action_cursor_down()
            else:
                lv.action_cursor_up()
        except Exception:
            pass

    # ── View switch actions (bound to 1-4) ────────────────────────────────────

    def action_view_today(self) -> None:
        self.current_view   = "today"
        self._sidebar_index = 0
        self._refresh(preserve_cursor=False)
        self._enter_tasklist()

    def action_view_inbox(self) -> None:
        self.current_view   = "inbox"
        self._sidebar_index = 1
        self._refresh(preserve_cursor=False)
        self._enter_tasklist()

    def action_view_someday(self) -> None:
        self.current_view   = "someday"
        self._sidebar_index = 2
        self._refresh(preserve_cursor=False)
        self._enter_tasklist()

    def action_view_projects(self) -> None:
        self.current_view   = "projects"
        self._sidebar_index = 3
        self._refresh(preserve_cursor=False)
        self._enter_tasklist()

    def _open_selected_project(self) -> None:
        pname = self._selected_project()
        if not pname:
            self._set_status("no project selected")
            return
        self.current_view = f"project:{pname}"
        self._sidebar_index = 3
        self._refresh(preserve_cursor=False)
        self._enter_tasklist()

    def _exit_project_view(self) -> None:
        pname = self._active_project_filter()
        self.current_view = "projects"
        self._sidebar_index = 3
        self._refresh(preserve_cursor=False)
        self._enter_tasklist()
        if pname:
            def restore_proj() -> None:
                try:
                    lv = self.query_one("#proj_list", ListView)
                    for i, child in enumerate(lv.children):
                        if getattr(child, "proj_name", None) == pname:
                            lv.index = i
                            break
                except Exception:
                    pass
                self._update_detail_panel()
            self.call_after_refresh(restore_proj)

    # ── Task operations ───────────────────────────────────────────────────────

    def _do_add_task(self) -> None:
        default_project = self._active_project_filter() or ""
        default_list = (
            self.current_view
            if self.current_view in ("today", "inbox", "someday")
            else "inbox"
        )

        def on_result(result: dict | None) -> None:
            if not result:
                return

            project_name = result.get("project", "")

            def finalize_add() -> None:
                self._snapshot()

                task = make_task(
                    result["title"],
                    result["list"],
                    result.get("project", ""),
                    result.get("due"),
                    result.get("recur"),
                )

                mit_warn = ""
                limit = get_mit_limit()
                if result.get("is_mit"):
                    if self._active_mit_count() < limit:
                        task["is_mit"] = True
                    else:
                        mit_warn = f" (MIT limit {limit} reached)"

                self.data["tasks"].append(task)

                ob = self.data.setdefault("onboarding", {})
                ob["first_task_added"] = True
                if task["is_mit"]:
                    ob["first_mit_set"] = True

                save_data(self.data)

                # Stay in project view if adding inside a matching project view;
                # otherwise switch to the task's target list.
                stay_in_project = (
                    self.current_view.startswith("project:")
                    and task.get("project") == self._active_project_filter()
                )
                if (not stay_in_project
                        and result["list"] in ("today", "inbox", "someday")
                        and result["list"] != self.current_view):
                    self.current_view   = result["list"]
                    self._sidebar_index = VIEWS.index(self.current_view)

                self._refresh(preserve_cursor=False)
                self._enter_tasklist()

                def select_new_task() -> None:
                    try:
                        lv = self.query_one("#task_list", ListView)
                        for i, child in enumerate(lv.children):
                            if getattr(child, "task_data", {}).get("id") == task["id"]:
                                lv.index = i
                                break
                    except Exception:
                        pass
                    self._update_detail_panel()

                self.call_after_refresh(select_new_task)

                proj_tag = f"  +{escape(task['project'])}" if task.get("project") else ""
                self._set_status(
                    f"⚡ added to {result['list']}: {escape(task['title'])}{proj_tag}{mit_warn}"
                )

            if project_name:
                projects = self.data.setdefault("projects", [])
                if project_name not in projects:
                    def on_confirm(confirm: bool | None) -> None:
                        if confirm:
                            projects.append(project_name)
                            save_data(self.data)
                        else:
                            result["project"] = ""
                        finalize_add()

                    self.push_screen(
                        ConfirmModal(
                            f"Project [bold]#{escape(project_name)}[/] is not in your list yet.\n\n"
                            f"[dim]Create it and tag this task?[/]"
                        ),
                        on_confirm,
                    )
                    return

            finalize_add()

        self.push_screen(AddTaskModal(default_list, default_project), on_result)

    def _do_toggle_done(self) -> None:
        task = self._selected_task()
        if not task:
            self._set_status("no task selected")
            return
        self._snapshot()
        prev_streak = self.data.get("streaks", {}).get("count", 0)
        set_task_done(task, not task["done"])
        if task["done"]:
            update_streak(self.data)
            new_streak = self.data.get("streaks", {}).get("count", 0)
            if new_streak > prev_streak:
                self._set_status(f"✓ done  •  🔥 streak {new_streak}d!")
            else:
                self._set_status("✓ done")
        else:
            # If un-completing a task that was a MIT and limit is already full, unstar it safely
            if task.get("is_mit") and self._active_mit_count() > get_mit_limit():
                task["is_mit"] = False
            self._set_status("○ marked undone")
        save_data(self.data)
        self._refresh()

    def _do_toggle_mit(self) -> None:
        task = self._selected_task()
        if not task:
            self._set_status("no task selected")
            return
        if task.get("done"):
            self._set_status("can't star a completed task")
            return
        limit = get_mit_limit()
        self._snapshot()
        if not task["is_mit"]:
            active = self._active_mit_count()
            if active >= limit:
                self.history.pop()  # no-op snapshot
                self._set_status(f"★ already {limit} MITs — complete one first")
                return
            task["is_mit"] = True
            n = active + 1
            if task["list"] != "today":
                task["list"] = "today"
                self._set_status(f"★ MIT set ({n}/{limit}) — moved to today")
            else:
                self._set_status(f"★ MIT set ({n}/{limit})")
            ob = self.data.setdefault("onboarding", {})
            ob["first_mit_set"] = True
        else:
            task["is_mit"] = False
            self._set_status("★ MIT removed")
        save_data(self.data)
        self._refresh()

    def _do_delete_task(self) -> None:
        task = self._selected_task()
        if not task:
            self._set_status("no task selected")
            return

        if self._pending_delete_id == task["id"]:
            self._snapshot()
            self.data["tasks"] = [
                t for t in self.data["tasks"] if t["id"] != task["id"]
            ]
            save_data(self.data)
            self._pending_delete_id = None
            if self._pending_delete_timer:
                self._pending_delete_timer.stop()
                self._pending_delete_timer = None
            self._refresh()
            self._set_status("✗ deleted  \\[u] to undo")
        else:
            self._pending_delete_id = task["id"]
            self._set_status(
                "✗ press \\[D] again to confirm delete, any other key to cancel"
            )
            if self._pending_delete_timer:
                self._pending_delete_timer.stop()
            self._pending_delete_timer = self.set_timer(
                3.0, self._cancel_pending_delete
            )

    def _cancel_pending_delete(self) -> None:
        if self._pending_delete_id:
            self._pending_delete_id    = None
            self._pending_delete_timer = None
            self._set_status("")

    def _do_edit_task(self) -> None:
        task = self._selected_task()
        if not task:
            self._set_status("no task selected")
            return

        def on_result(result: dict | None) -> None:
            if not result:
                return

            project_name = result.get("project", "")

            def finalize_edit() -> None:
                self._snapshot()
                limit = get_mit_limit()
                status_msg = "task updated"
                for t in self.data["tasks"]:
                    if t["id"] == result["id"]:
                        was_mit = bool(t.get("is_mit"))
                        want_mit = bool(result.get("is_mit"))

                        t["title"]   = result["title"]
                        t["project"] = result["project"]
                        t["list"]    = result["list"]
                        t["due"]     = result["due"]
                        t["recur"]   = result["recur"]

                        if t.get("done"):
                            # Don't allow starring completed tasks via edit
                            pass
                        elif want_mit and not was_mit:
                            if self._active_mit_count() < limit:
                                t["is_mit"] = True
                                ob = self.data.setdefault("onboarding", {})
                                ob["first_mit_set"] = True
                            else:
                                t["is_mit"] = False
                                status_msg = f"task updated (MIT limit {limit} reached)"
                        else:
                            t["is_mit"] = want_mit
                        break
                save_data(self.data)
                self._set_status(status_msg)
                self._refresh()

            if project_name:
                projects = self.data.setdefault("projects", [])
                if project_name not in projects:
                    def on_confirm(confirm: bool | None) -> None:
                        if confirm:
                            projects.append(project_name)
                            save_data(self.data)
                        else:
                            result["project"] = ""
                        finalize_edit()

                    self.push_screen(
                        ConfirmModal(
                            f"Project [bold]#{escape(project_name)}[/] is not in your list yet.\n\n"
                            f"[dim]Create it and keep this tag on the task?[/]"
                        ),
                        on_confirm,
                    )
                    return

            finalize_edit()

        self.push_screen(EditTaskModal(task), on_result)

    def _do_edit_notes(self) -> None:
        task = self._selected_task()
        if not task:
            self._set_status("no task selected")
            return

        def on_result(notes: str | None) -> None:
            if notes is not None:
                self._snapshot()
                task["notes"] = notes
                save_data(self.data)
                indicator = "  ¬" if notes.strip() else ""
                self._set_status(f"notes saved{indicator}")
                self._refresh()

        self.push_screen(NoteModal(task), on_result)

    def _do_move(self, target: str) -> None:
        task = self._selected_task()
        if not task:
            self._set_status("no task selected")
            return
        if task["list"] == target:
            self._set_status(f"already in {target}")
            return
        self._snapshot()
        task["list"] = target
        save_data(self.data)
        self._set_status(f"→ moved to {target}")
        self._refresh()

    def _do_reorder(self, delta: int) -> None:
        """Move the selected task up (-1) or down (+1) within its bucket."""
        task = self._selected_task()
        if not task:
            return

        view_tasks, _ = self._tasks_for_view()

        def bucket(t: dict) -> int:
            if t["done"]:
                return 2
            return 0 if t["is_mit"] else 1

        same_bucket = [t for t in view_tasks if bucket(t) == bucket(task)]
        try:
            pos = next(i for i, t in enumerate(same_bucket) if t["id"] == task["id"])
        except StopIteration:
            return

        new_pos = pos + delta
        if new_pos < 0 or new_pos >= len(same_bucket):
            return

        neighbor = same_bucket[new_pos]
        all_tasks = self.data["tasks"]
        idx_a = next(i for i, t in enumerate(all_tasks) if t["id"] == task["id"])
        idx_b = next(i for i, t in enumerate(all_tasks) if t["id"] == neighbor["id"])

        self._snapshot()
        all_tasks[idx_a], all_tasks[idx_b] = all_tasks[idx_b], all_tasks[idx_a]
        save_data(self.data)
        self._refresh()

    def _do_toggle_hide_done(self) -> None:
        self._hide_done = not self._hide_done
        self.config["hide_done"] = self._hide_done
        save_config(self.config)
        self._set_status("completed tasks hidden" if self._hide_done else "completed tasks shown")
        self._refresh()

    def _do_archive_done(self) -> None:
        proj_filter = self._active_project_filter()
        list_filter = self.current_view if self.current_view in ("today", "inbox", "someday") else None

        self._snapshot()
        count = archive_completed(
            self.data,
            list_filter=list_filter,
            project_filter=proj_filter,
        )
        if count == 0:
            self.history.pop()
            self._set_status("no completed tasks to archive")
            return

        save_data(self.data)
        self._refresh()
        self._set_status(f"archived {count} completed task{'s' if count != 1 else ''}  \\[u] to undo")

    def _do_undo(self) -> None:
        if not self.history:
            self._set_status("nothing to undo")
            return
        self.data = self.history.pop()
        save_data(self.data)
        self._set_status("↩ undone")
        self._refresh(preserve_cursor=False)

    def _do_search(self) -> None:
        self.action_global_search()

    def action_global_search(self) -> None:
        tasks = self.data.get("tasks", [])
        projects = self.data.get("projects", [])

        def on_result(result: dict | None) -> None:
            if not result:
                return

            kind = result.get("kind")
            if kind == "project":
                project = result.get("project")
                if not project:
                    return
                self.current_view = f"project:{project}"
                self._sidebar_index = 3
                self._refresh(preserve_cursor=False)
                self._enter_tasklist()
                return

            if kind == "task":
                task_id = result.get("task_id")
                if not task_id:
                    return
                task = next((t for t in self.data.get("tasks", []) if t.get("id") == task_id), None)
                if not task:
                    self._set_status("search result no longer exists")
                    return
                if task.get("done") and self._hide_done:
                    self._hide_done = False
                    self.config["hide_done"] = False
                    save_config(self.config)
                target_view = task.get("list", "today")
                if target_view not in ("today", "inbox", "someday"):
                    target_view = "today"
                self.current_view = target_view
                self._sidebar_index = VIEWS.index(target_view)
                self._refresh(preserve_cursor=False)
                self._enter_tasklist()

                def select_task() -> None:
                    try:
                        lv = self.query_one("#task_list", ListView)
                        for i, child in enumerate(lv.children):
                            if getattr(child, "task_data", {}).get("id") == task_id:
                                lv.index = i
                                break
                    except Exception:
                        pass
                    self._update_detail_panel()

                self.call_after_refresh(select_task)

        self.push_screen(GlobalSearchModal(tasks, projects), on_result)

    # ── Project operations ────────────────────────────────────────────────────

    def _do_add_project(self) -> None:
        def on_result(name: str | None) -> None:
            if not name:
                return
            name     = name.strip().lower()
            projects = self.data.setdefault("projects", [])
            if name in projects:
                self._set_status(f"'{escape(name)}' already exists")
                return
            self._snapshot()
            projects.append(name)
            save_data(self.data)
            self._set_status(f"project '{escape(name)}' created")
            self._refresh()

        self.push_screen(ProjectAddModal(), on_result)

    def _do_delete_project(self) -> None:
        pname = self._selected_project()
        if not pname:
            self._set_status("no project selected")
            return

        count = sum(1 for t in self.data["tasks"] if t.get("project") == pname)
        msg   = (
            f'delete "{escape(pname)}"? ({count} task{"s" if count != 1 else ""} will lose tag)'
            if count else
            f'delete "{escape(pname)}"?'
        )

        def on_confirm(ok: bool | None) -> None:
            if ok:
                self._snapshot()
                self.data["projects"] = [
                    p for p in self.data.get("projects", []) if p != pname
                ]
                for t in self.data.get("tasks", []):
                    if t.get("project") == pname:
                        t["project"] = ""
                for t in self.data.get("archive", []):
                    if t.get("project") == pname:
                        t["project"] = ""
                save_data(self.data)
                self._set_status(f"'{escape(pname)}' deleted  \\[u] to undo")
                self._refresh()

        self.push_screen(ConfirmModal(msg), on_confirm)

    # ── Weekly review ─────────────────────────────────────────────────────────

    def action_weekly_review(self) -> None:
        order   = {"inbox": 0, "today": 1, "someday": 2}
        pending = sorted(
            [t for t in self.data["tasks"] if not t.get("done")],
            key=lambda t: order.get(t["list"], 3),
        )
        if not pending:
            self._set_status("no pending tasks to review")
            return

        def on_result(changes: list | None) -> None:
            if not changes:
                self._set_status("review cancelled")
                self._refresh()
                return
            self._snapshot()
            remove_ids: set[str] = set()
            for task_id, action in changes:
                if action == "delete":
                    remove_ids.add(task_id)
                else:
                    for t in self.data["tasks"]:
                        if t["id"] == task_id:
                            t["list"] = action
            if remove_ids:
                self.data["tasks"] = [
                    t for t in self.data["tasks"] if t["id"] not in remove_ids
                ]
            save_data(self.data)
            n_del   = len(remove_ids)
            n_moved = sum(1 for _, a in changes if a != "delete")
            self._set_status(
                f"✓ review done — {n_moved} moved, {n_del} deleted"
            )
            self._refresh()

        self.push_screen(ReviewScreen(pending), on_result)

    # ── Theme cycling ─────────────────────────────────────────────────────────

    def action_cycle_theme(self) -> None:
        current    = self.config.get("theme", "dark")
        next_theme = get_next_theme(current)
        if next_theme in THEMES:
            self.register_theme(THEMES[next_theme])
            self.theme = next_theme
        self.config["theme"] = next_theme
        save_config(self.config)
        self._set_status(f"theme: {next_theme}")

    # ── Help ──────────────────────────────────────────────────────────────────

    def action_show_help(self) -> None:
        self.push_screen(HelpModal(build_help_text()))
