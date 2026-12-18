"""Single source for help screen content — aligned columns, short lines."""
from __future__ import annotations

from mits.data import get_mit_limit

# Key column width (monospace); keeps keys + descriptions on one line in the modal.
_K = 18


def _row(key: str, desc: str) -> str:
    return f"  [dim]{key.ljust(_K)}[/] {desc}"


def build_help_text(mit_limit: int | None = None) -> str:
    """Rich markup for HelpModal / ? help."""
    limit = mit_limit if mit_limit is not None else get_mit_limit()
    return "\n".join(
        [
            "[bold]NAVIGATION[/]",
            "",
            _row("j k ↑↓", "move up / down"),
            _row("h · Esc", "back to sidebar [dim](or projects)[/]"),
            _row("Enter · l · o", "open view / drill into project"),
            _row("Tab", "sidebar ↔ task list"),
            _row("Ctrl+j", "focus list · else ↓"),
            _row("Ctrl+k", "focus sidebar · else ↑"),
            _row("1 … 4", "Today · Inbox · Someday · Projects"),
            "",
            "[bold]TASK ACTIONS[/]",
            "",
            _row("Space", "toggle done ✓"),
            _row("m", f"toggle MIT ★ [dim](max {limit})[/]"),
            _row("e", "edit task"),
            _row("n", "notes"),
            _row("J / K", "reorder task down / up"),
            _row("x", "show / hide completed"),
            _row("c", "archive completed tasks"),
            _row("D", "delete · [dim]D again to confirm[/]"),
            _row("u", "undo"),
            "",
            "[bold]MOVEMENT[/]",
            "",
            _row("M", "→ Today"),
            _row("i", "→ Inbox"),
            _row("s", "→ Someday"),
            "",
            "[bold]PROJECTS[/]",
            "",
            _row("Enter · o", "open project tasks"),
            _row("N", "new project"),
            _row("D", "delete project"),
            "",
            "[bold]ADD TASK[/]",
            "",
            _row("a", "open add prompt [dim](live preview)[/]"),
            _row("line", "title +proj due:fri recur:daily today: ★"),
            _row("due", "today · tomorrow · weekday · +N · YYYY-MM-DD"),
            _row("recur", "daily · weekly · weekdays"),
            "",
            "[bold]APP[/]",
            "",
            _row("/ · f f", "global fuzzy search"),
            _row("v", "toggle detail panel"),
            _row("W", "weekly review"),
            _row("t", "cycle theme"),
            _row("?", "this help"),
            _row("q", "quit"),
            "",
            "[dim]any key — close[/]",
        ]
    )


HELP_TEXT = build_help_text()
