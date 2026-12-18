"""widgets/sidebar.py — responsive navigable sidebar + compact top bar"""
from __future__ import annotations

from rich.markup import escape
from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.message import Message
from textual.widgets import Static

from mits.logo import LOGO_SIDEBAR

VIEWS       = ["today", "inbox", "someday", "projects"]
VIEW_LABELS = {
    "today":    "Today",
    "inbox":    "Inbox",
    "someday":  "Someday",
    "projects": "Projects",
}
VIEW_SHORT = {
    "today":    "1:Today",
    "inbox":    "2:Inbox",
    "someday":  "3:Someday",
    "projects": "4:Proj",
}


class _NavItem(Static):
    """Clickable view entry used in Sidebar and CompactNav."""

    def __init__(self, view_key: str, **kwargs) -> None:
        super().__init__("", **kwargs)
        self.view_key = view_key

    def on_click(self) -> None:
        self.post_message(Sidebar.ViewClicked(self.view_key))


class CompactNav(Horizontal):
    """Single-row top navigation bar displayed on narrow terminals (< 72 cols)."""

    DEFAULT_CSS = """
    CompactNav {
        height: 1;
        width: 100%;
        background: $background;
        border-bottom: none;
        padding: 0 1;
        display: none;
    }
    CompactNav _NavItem {
        width: auto;
        height: 1;
        margin-right: 2;
    }
    """

    def compose(self) -> ComposeResult:
        for view_key in VIEWS:
            yield _NavItem(view_key, id=f"cnav_{view_key}")

    def render_tabs(
        self,
        active_view: str,
        counts: dict[str, int],
        overdue: int = 0,
    ) -> None:
        effective = "projects" if active_view.startswith("project:") else active_view
        for view_key in VIEWS:
            label = VIEW_SHORT[view_key]
            count = counts.get(view_key, 0)
            od = f" [$error]!{overdue}[/]" if (view_key == "today" and overdue) else ""
            if view_key == effective:
                txt = f"[bold $accent]{label}({count})[/]{od}"
            else:
                txt = f"[dim]{label}({count})[/]{od}"
            self.query_one(f"#cnav_{view_key}", _NavItem).update(txt)


class Sidebar(VerticalScroll):
    class ViewClicked(Message):
        """Posted when a user clicks a view in the sidebar or compact nav."""

        def __init__(self, view_key: str) -> None:
            super().__init__()
            self.view_key = view_key

    DEFAULT_CSS = """
    Sidebar {
        width: 22;
        height: 100%;
        border-right: solid $boost;
        background: $background;
        padding: 0 0 0 1;
        scrollbar-size: 0 0;
    }
    Sidebar.--medium {
        width: 20;
    }
    Sidebar.--active {
        border-right: solid $accent;
    }
    Sidebar Static {
        height: 1;
        text-wrap: nowrap;
        text-overflow: ellipsis;
        overflow-x: hidden;
    }
    #sb_logo      { height: 3; margin-bottom: 1; }
    #sb_proj_list { height: auto; text-wrap: wrap; }
    #sb_stats     { height: auto; margin-top: 1; }
    #sb_focus_tip { height: auto; color: $text-muted; margin-top: 1; }
    """

    def __init__(self, projects: list[str]) -> None:
        super().__init__()
        self._projects: list[str]            = projects
        self._counts:   dict[str, int]       = {}
        self._overdue:  int                  = 0
        self._project_counts: dict[str, int] = {}
        self._active_project: str | None     = None

    def compose(self) -> ComposeResult:
        yield Static(LOGO_SIDEBAR, id="sb_logo")
        yield Static("[dim]VIEWS[/]",            id="sb_views_hdr")
        yield Static("[dim]─────[/]",            id="sb_views_div")
        yield _NavItem("today",    id="nav_today")
        yield _NavItem("inbox",    id="nav_inbox")
        yield _NavItem("someday",  id="nav_someday")
        yield _NavItem("projects", id="nav_projects")
        yield Static("",                         id="sb_gap")
        yield Static("[dim]PROJECTS[/]",         id="sb_proj_hdr")
        yield Static("[dim]─────────[/]",        id="sb_proj_div")
        yield Static("",                         id="sb_proj_list")
        yield Static("",                         id="sb_stats")
        yield Static("",                         id="sb_focus_tip")

    def set_short_mode(self, short: bool) -> None:
        """Hide decorative logo and tip on short terminals so nav + projects fit."""
        try:
            self.query_one("#sb_logo", Static).display = not short
            self.query_one("#sb_focus_tip", Static).display = not short
            self.query_one("#sb_gap", Static).display = not short
        except Exception:
            pass

    # ── Nav rendering ─────────────────────────────────────────────────────────

    def render_nav(
        self,
        active_view:     str,
        cursor_index:    int,
        sidebar_focused: bool,
    ) -> None:
        """Re-render all nav items based on current state."""
        od = f" [bold $error]!{self._overdue}[/]" if self._overdue else ""
        if active_view.startswith("project:"):
            self._active_project = active_view.split(":", 1)[1]
            effective_view = "projects"
        else:
            self._active_project = None
            effective_view = active_view

        for i, view_key in enumerate(VIEWS):
            label  = VIEW_LABELS[view_key]
            count  = self._counts.get(view_key, 0)
            nav_id = f"#nav_{view_key}"
            extra  = od if view_key == "today" else ""

            is_cursor = sidebar_focused and i == cursor_index
            is_active = view_key == effective_view

            if is_cursor:
                line = f"[bold $accent]> {label:<9} ({count}){extra}[/]"
            elif is_active:
                line = f"[bold]  {label:<9} ({count}){extra}[/]"
            else:
                line = f"[dim]  {label:<9} ({count}){extra}[/]"

            self.query_one(nav_id, Static).update(line)

        self._render_projects()

    # ── Count / stats updates ─────────────────────────────────────────────────

    def update_counts(
        self,
        today:    int,
        inbox:    int,
        someday:  int,
        projects: int,
        overdue:  int = 0,
        project_counts: dict[str, int] | None = None,
    ) -> None:
        self._counts = {
            "today":    today,
            "inbox":    inbox,
            "someday":  someday,
            "projects": projects,
        }
        self._overdue = overdue
        self._project_counts = project_counts or {}
        self._render_projects()

    def update_stats(
        self,
        done_today:  int,
        total_today: int,
        mits_done:   int,
        mits_total:  int,
        streak:      int,
    ) -> None:
        parts = [f"[dim]✓ {done_today}/{total_today}[/]"]
        if mits_total:
            parts.append(f"[dim]★ {mits_done}/{mits_total}[/]")
        if streak > 0:
            parts.append(f"[dim]🔥{streak}d[/]")
        self.query_one("#sb_stats", Static).update("  ".join(parts))
        self.query_one(
            "#sb_focus_tip",
            Static,
        ).update("[dim]Tab switch • / search[/]")

    def set_projects(self, projects: list[str]) -> None:
        """Update the project list (called when projects are added/removed)."""
        self._projects = projects
        self._render_projects()

    def _render_projects(self) -> None:
        """Re-render the project list inside #sb_proj_list."""
        try:
            container = self.query_one("#sb_proj_list", Static)
        except Exception:
            return

        if not self._projects:
            container.update("[dim]  (none)[/]")
            return

        lines = []
        ordered = sorted(
            self._projects,
            key=lambda p: (-self._project_counts.get(p, 0), p),
        )
        visible = ordered[:6]
        if (self._active_project
                and self._active_project in ordered
                and self._active_project not in visible):
            visible = visible[:5] + [self._active_project]

        for p in visible:
            n = self._project_counts.get(p, 0)
            safe_p = escape(p)
            suffix = f" ({n})" if n else ""
            if p == self._active_project:
                lines.append(f"[bold $accent]  ▸ {safe_p}{suffix}[/]")
            else:
                lines.append(f"[dim]  ◦ {safe_p}{suffix}[/]")

        hidden = len(ordered) - len(visible)
        if hidden > 0:
            lines.append(f"[dim]  … +{hidden} more[/]")
        container.update("\n".join(lines))
