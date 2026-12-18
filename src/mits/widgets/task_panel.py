"""widgets/task_panel.py — TaskRow, TaskPanel with safe markup & hide-done"""
from __future__ import annotations

from rich.markup import escape
from textual.app import ComposeResult
from textual.containers import Container
from textual.widgets import ListItem, ListView, Static

from mits.data import due_label, get_mit_limit, is_overdue

ESC = "\\"
RECUR_ICON = {"daily": "↻", "weekly": "↺", "weekdays": "↺"}


def _highlight(text: str, query: str) -> str:
    """Escape text and highlight matching substring in accent color."""
    if not query:
        return escape(text)
    lower = text.lower()
    q     = query.lower()
    idx   = lower.find(q)
    if idx == -1:
        return escape(text)
    return (
        escape(text[:idx])
        + f"[bold $accent]{escape(text[idx : idx + len(q)])}[/]"
        + escape(text[idx + len(q):])
    )


class TaskRow(ListItem):
    DEFAULT_CSS = """
    TaskRow { padding: 0 1; height: 1; }
    TaskRow > Static {
        width: 1fr;
        text-wrap: nowrap;
        text-overflow: ellipsis;
        overflow-x: hidden;
    }
    """

    def __init__(self, task: dict, search: str = "", show_list: bool = False) -> None:
        super().__init__()
        self.task_data  = task
        self._search    = search
        self._show_list = show_list

    def compose(self) -> ComposeResult:
        yield Static(self._render_text())

    def _render_text(self) -> str:
        t       = self.task_data
        overdue = is_overdue(t)
        q       = self._search

        # ★ column (2 chars wide)
        if t.get("is_mit") and not t.get("done"):
            star = "[bold $accent]★[/] "
        elif t.get("is_mit") and t.get("done"):
            star = "[dim]★[/] "
        else:
            star = "  "

        # recur icon (1 char wide)
        rec = f"[dim]{RECUR_ICON[t['recur']]}[/]" if t.get("recur") in RECUR_ICON else " "

        # checkbox
        check = "[dim][✓][/]" if t["done"] else "[ ]"

        # title styling (always escaped for Rich markup safety)
        raw = t.get("title", "")
        hl  = _highlight(raw, q)

        if t["done"]:
            title = f"[dim]{hl}[/]"
        elif overdue:
            title = f"[$error]{hl}[/]"
        elif t["is_mit"]:
            title = f"[bold]{hl}[/]"
        else:
            title = hl

        # due date label
        due = f" {due_label(t)}" if t.get("due") else ""

        # list badge (useful inside project drill-down view)
        list_badge = ""
        if self._show_list and t.get("list"):
            list_badge = f"  [dim]↳ {escape(t['list'])}[/]"

        # project tag
        proj = ""
        if t.get("project") and not self._show_list:
            pt   = f"#{t['project']}"
            proj = f"  [dim]{_highlight(pt, q)}[/]"

        # notes indicator
        notes = " [dim]¬[/]" if t.get("notes") else ""

        return f"{star}{rec}{check} {title}{due}{proj}{list_badge}{notes}"

    def refresh_label(self) -> None:
        self.query_one(Static).update(self._render_text())


class TaskPanel(Container):
    DEFAULT_CSS = """
    TaskPanel {
        width: 1fr;
        height: 1fr;
        background: $background;
        padding: 0 1;
    }
    #panel_title {
        height: 1;
        padding: 1 0 0 0;
        text-wrap: nowrap;
        text-overflow: ellipsis;
        overflow-x: hidden;
    }
    #mit_status {
        height: 1;
        color: $text-muted;
        text-wrap: nowrap;
        text-overflow: ellipsis;
        overflow-x: hidden;
    }

    #task_list   { height: 1fr; border: none; }
    #empty_hint  { color: $text-muted; padding: 1 0; }
    """

    def compose(self) -> ComposeResult:
        yield Static("", id="panel_title")
        yield Static("", id="mit_status")
        yield ListView(id="task_list")
        yield Static("", id="empty_hint")

    # ── Load / render ─────────────────────────────────────────────────────────

    def load(
        self,
        tasks: list[dict],
        title: str,
        *,
        hide_done: bool = False,
        show_list: bool = False,
        active_mits_global: int | None = None,
    ) -> int:
        self.query_one("#panel_title", Static).update(title)

        mits    = [t for t in tasks if     t["is_mit"] and not t["done"]]
        regular = [t for t in tasks if not t["is_mit"] and not t["done"]]
        done    = [t for t in tasks if     t["done"]]

        limit = get_mit_limit()
        n = active_mits_global if active_mits_global is not None else len(mits)
        E = ESC
        if n == 0:
            mit_line = f"[dim]no MITs — {E}[m] to mark[/]"
        elif n < limit:
            mit_line = f"[dim]MITs: {n}/{limit} — add {limit - n} more[/]"
        else:
            mit_line = f"[$accent]MITs: {limit}/{limit}[/]"

        if hide_done and done:
            mit_line += f"  [dim]•  {len(done)} done hidden ({E}[x] show)[/]"

        self.query_one("#mit_status", Static).update(mit_line)

        lv = self.query_one("#task_list", ListView)
        lv.clear()

        visible_tasks = mits + regular + ([] if hide_done else done)
        for t in visible_tasks:
            lv.append(TaskRow(t, show_list=show_list))

        hint = self.query_one("#empty_hint", Static)
        if not visible_tasks:
            if hide_done and done:
                hint.update(f"[dim]  all {len(done)} task(s) done.  {E}[x] to show completed.[/]")
            else:
                hint.update(f"[dim]  nothing here.  {E}[a] to add a task.[/]")
        else:
            hint.update("")

        return len(visible_tasks)
