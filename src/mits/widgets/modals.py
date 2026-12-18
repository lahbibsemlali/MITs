"""widgets/modals.py — minimal terminal-native modals (no buttons)"""
from __future__ import annotations

import re

from rich.markup import escape
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Container, VerticalScroll
from textual.events import Key
from textual.screen import ModalScreen
from textual.widgets import Input, ListItem, ListView, Static, TextArea

from mits.data import fuzzy_match, parse_quick_input
from mits.help_text import build_help_text

ESC = "\\"  # single backslash — Rich sees \[ as a literal [

_VALID_PROJECT_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")

# ── Shared Input CSS (injected into every modal) ──────────────────────────────

_INPUT_CSS = """
    Input {
        background: $boost;
        color: $foreground;
        border: tall $primary;
        height: 3;
        margin: 0;
    }
    Input:focus {
        border: tall $accent;
        background: $boost;
    }
"""


def _format_parse_preview(
    raw: str,
    default_list: str,
    default_project: str = "",
) -> str:
    """Return a concise live preview of parsed inline tokens."""
    stripped = raw.strip()
    if not stripped:
        base = f"[dim]→ {escape(default_list)}"
        if default_project:
            base += f"   #{escape(default_project)}"
        return base + "   •  +project  due:fri  recur:daily  ★[/]"

    parsed = parse_quick_input(stripped, default_list)
    project = parsed["project"] or default_project

    chips: list[str] = [f"[dim]→ {escape(parsed['list'])}[/]"]
    if project:
        chips.append(f"[bold]#{escape(project)}[/]")
    if parsed["due"]:
        chips.append(f"[bold]due:{escape(parsed['due'])}[/]")
    if parsed["recur"]:
        chips.append(f"[dim]↻ {escape(parsed['recur'])}[/]")
    if parsed["is_mit"]:
        chips.append("[$accent]★ MIT[/]")
    if not parsed["title"]:
        chips.append("[$error](enter a title)[/]")
    return "   ".join(chips)


# ── Add Task (single-field smart input with live preview) ────────────────────

class AddTaskModal(ModalScreen):
    DEFAULT_CSS = _INPUT_CSS + """
    AddTaskModal { align: center middle; }
    #dialog {
        width: 66;
        max-width: 94%;
        height: auto;
        max-height: 90%;
        border: solid $primary;
        background: $background;
        padding: 1 2;
    }
    #modal_title   { height: 1; margin-bottom: 1; }
    #parse_preview { height: 1; color: $text-muted; margin-top: 1; }
    #modal_hints   { height: 1; color: $text-muted; margin-top: 1; }
    """

    def __init__(self, current_list: str = "inbox", default_project: str = "") -> None:
        super().__init__()
        self.current_list = (
            current_list if current_list in ("today", "inbox", "someday") else "inbox"
        )
        self.default_project = default_project

    def compose(self) -> ComposeResult:
        with Container(id="dialog"):
            hdr = (
                f"[bold $accent]add task[/]  [dim](#{escape(self.default_project)})[/]"
                if self.default_project
                else "[bold $accent]add task[/]"
            )
            yield Static(hdr, id="modal_title")
            yield Input(
                placeholder="fix the bug  +project  due:fri  recur:daily  ★",
                id="inp_quick",
            )
            yield Static(
                _format_parse_preview("", self.current_list, self.default_project),
                id="parse_preview",
            )
            yield Static(
                f"[$accent]{ESC}[enter][/][dim] add[/]   "
                f"[$accent]{ESC}[esc][/][dim] cancel[/]",
                id="modal_hints",
            )

    def on_mount(self) -> None:
        self.query_one("#inp_quick", Input).focus()

    def on_key(self, event: Key) -> None:
        if event.key == "escape":
            event.stop()
            self.dismiss(None)

    @on(Input.Changed, "#inp_quick")
    def _update_preview(self, event: Input.Changed) -> None:
        self.query_one("#parse_preview", Static).update(
            _format_parse_preview(event.value, self.current_list, self.default_project)
        )

    @on(Input.Submitted, "#inp_quick")
    def _submit(self, event: Input.Submitted) -> None:
        raw = self.query_one("#inp_quick", Input).value.strip()
        if not raw:
            return
        result = parse_quick_input(raw, self.current_list)
        if not result["title"]:
            return
        if not result["project"] and self.default_project:
            result["project"] = self.default_project
        self.dismiss(result)


# ── Edit Task ─────────────────────────────────────────────────────────────────

class EditTaskModal(ModalScreen):
    DEFAULT_CSS = _INPUT_CSS + """
    EditTaskModal { align: center middle; }
    #edit_dialog {
        width: 66;
        max-width: 94%;
        height: auto;
        max-height: 90%;
        border: solid $primary;
        background: $background;
        padding: 1 2;
    }
    #edit_title    { height: 1; margin-bottom: 1; }
    #parse_preview { height: 1; color: $text-muted; margin-top: 1; }
    #edit_hints    { height: 1; color: $text-muted; margin-top: 1; }
    """

    def __init__(self, task: dict) -> None:
        super().__init__()
        self.task_data = task

    def _compile_to_string(self) -> str:
        t = self.task_data
        parts = [t["title"]]
        if t.get("project"):
            parts.append(f"+{t['project']}")
        if t.get("list"):
            parts.append(f"{t['list']}:")
        if t.get("due"):
            parts.append(f"due:{t['due']}")
        if t.get("recur"):
            parts.append(f"recur:{t['recur']}")
        if t.get("is_mit") and not t.get("done"):
            parts.append("★")
        return "  ".join(parts)

    def compose(self) -> ComposeResult:
        initial = self._compile_to_string()
        old_list = self.task_data.get("list", "inbox")
        with Container(id="edit_dialog"):
            yield Static("[bold $accent]edit task[/]", id="edit_title")
            yield Input(
                value=initial,
                id="inp_quick",
                select_on_focus=False,
            )
            yield Static(
                _format_parse_preview(initial, old_list),
                id="parse_preview",
            )
            yield Static(
                f"[$accent]{ESC}[enter][/][dim] save[/]   "
                f"[$accent]{ESC}[esc][/][dim] cancel[/]",
                id="edit_hints",
            )

    def on_mount(self) -> None:
        inp = self.query_one("#inp_quick", Input)
        inp.focus()
        inp.cursor_position = len(inp.value)

    def on_key(self, event: Key) -> None:
        if event.key == "escape":
            event.stop()
            self.dismiss(None)

    @on(Input.Changed, "#inp_quick")
    def _update_preview(self, event: Input.Changed) -> None:
        old_list = self.task_data.get("list", "inbox")
        self.query_one("#parse_preview", Static).update(
            _format_parse_preview(event.value, old_list)
        )

    @on(Input.Submitted, "#inp_quick")
    def _submit(self, event: Input.Submitted) -> None:
        raw = self.query_one("#inp_quick", Input).value.strip()
        if not raw:
            return

        old_list = self.task_data.get("list", "inbox")
        result = parse_quick_input(raw, old_list)
        if not result["title"]:
            return

        result["id"] = self.task_data["id"]
        self.dismiss(result)


# ── Global Fuzzy Search ───────────────────────────────────────────────────────

class SearchResultRow(ListItem):
    """Single search result row for global search."""

    def __init__(self, result: dict) -> None:
        super().__init__()
        self.result = result

    def compose(self) -> ComposeResult:
        yield Static(self.result.get("label", ""))


class GlobalSearchModal(ModalScreen):
    DEFAULT_CSS = _INPUT_CSS + """
    GlobalSearchModal { align: center middle; }
    #search_dialog {
        width: 84;
        max-width: 95%;
        height: 26;
        max-height: 90%;
        border: solid $primary;
        background: $background;
        padding: 1 2;
    }
    #search_title   { height: 1; margin-bottom: 1; }
    #search_summary { height: 1; color: $text-muted; }
    #search_list    { height: 1fr; border: none; margin-top: 1; }
    #search_hint    { height: 1; color: $text-muted; margin-top: 1; }
    """
    BINDINGS = [
        Binding("escape",       "cancel",    show=False),
        Binding("enter",        "choose",    show=False),
        Binding("down,ctrl+j",  "move_down", show=False),
        Binding("up,ctrl+k",    "move_up",   show=False),
    ]

    def __init__(self, tasks: list[dict], projects: list[str]) -> None:
        super().__init__()
        self._tasks    = tasks
        self._projects = projects
        self._results: list[dict] = []

    def compose(self) -> ComposeResult:
        with Container(id="search_dialog"):
            yield Static("[bold $accent]global search[/]", id="search_title")
            yield Input(
                placeholder="fuzzy search tasks, notes, projects, list...",
                id="search_input",
            )
            yield Static("", id="search_summary")
            yield ListView(id="search_list")
            yield Static(
                "[dim]type to filter  •  ↑↓ / Ctrl+j/k move  •  Enter open  •  Esc cancel[/]",
                id="search_hint",
            )

    def on_mount(self) -> None:
        self.query_one("#search_input", Input).focus()
        self._render_results("")

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "search_input":
            self._render_results(event.value)

    @on(Input.Submitted, "#search_input")
    def _submit_search(self, event: Input.Submitted) -> None:
        event.stop()
        self.action_choose()

    def _render_results(self, query: str) -> None:
        q = query.strip().lower()
        results: list[dict] = []
        proj_counts: dict[str, int] = {}

        for t in self._tasks:
            p = t.get("project", "")
            if p:
                proj_counts[p] = proj_counts.get(p, 0) + 1

        for t in self._tasks:
            title   = t.get("title", "")
            project = t.get("project", "")
            lst     = t.get("list", "")
            due     = str(t.get("due") or "")
            recur   = str(t.get("recur") or "")
            notes   = t.get("notes", "")

            note_hit = False
            if q:
                m_title, s_title = fuzzy_match(q, title)
                m_proj,  s_proj  = fuzzy_match(q, project) if project else (False, 0)
                hay = f"{title} #{project} {lst} {due} {recur}"
                m_hay, s_hay = fuzzy_match(q, hay)
                m_notes, s_notes = fuzzy_match(q, notes) if notes else (False, 0)

                if not (m_title or m_proj or m_hay or m_notes):
                    continue

                score = max(
                    s_title + 20 if m_title else 0,
                    s_proj + 10 if m_proj else 0,
                    s_hay if m_hay else 0,
                    max(1, s_notes - 15) if m_notes else 0,
                )
                if m_notes and not (m_title or m_proj or m_hay):
                    note_hit = True
            else:
                score = 20 if (t.get("is_mit") and not t.get("done")) else (5 if not t.get("done") else 1)

            mit        = "[$accent]★[/] " if t.get("is_mit") and not t.get("done") else ""
            done       = " [dim]✓ done[/]" if t.get("done") else ""
            proj       = f"  [dim]#{escape(project)}[/]" if project else ""
            due_part   = f"  [dim]due:{escape(due)}[/]" if due else ""
            recur_part = f"  [dim]↺ {escape(recur)}[/]" if recur else ""
            note_part  = "  [dim]¬ note[/]" if note_hit else ""

            results.append({
                "kind":    "task",
                "task_id": t.get("id"),
                "list":    lst,
                "score":   score,
                "label": (
                    f"[bold]task[/]  {mit}{escape(title)}{proj}  "
                    f"[dim]↳ {escape(lst)}[/]{due_part}{recur_part}{note_part}{done}"
                ),
            })

        for p in self._projects:
            if q:
                matched, p_score = fuzzy_match(q, p)
                if not matched:
                    continue
                score = p_score
            else:
                score = 2
            count = proj_counts.get(p, 0)
            results.append({
                "kind":    "project",
                "project": p,
                "score":   score + min(count, 15),
                "label": (
                    f"[bold]project[/]  [bold]#{escape(p)}[/]  "
                    f"[dim]({count} task{'s' if count != 1 else ''})[/]"
                ),
            })

        results.sort(
            key=lambda r: (
                -int(r.get("score", 0)),
                r.get("kind", ""),
                r.get("label", ""),
            )
        )
        self._results = results[:120]
        lv = self.query_one("#search_list", ListView)
        lv.clear()

        if not self._results:
            lv.append(SearchResultRow({"label": "[dim]no results[/]"}))
        else:
            for r in self._results:
                lv.append(SearchResultRow(r))

        if lv.children:
            lv.index = 0
        self.query_one("#search_summary", Static).update(
            f"[dim]{len(self._results)} result{'s' if len(self._results) != 1 else ''}[/]"
        )

    def action_cancel(self) -> None:
        self.dismiss(None)

    def action_move_down(self) -> None:
        lv = self.query_one("#search_list", ListView)
        if not lv.children:
            return
        if lv.index is None:
            lv.index = 0
            return
        lv.action_cursor_down()

    def action_move_up(self) -> None:
        lv = self.query_one("#search_list", ListView)
        if not lv.children:
            return
        if lv.index is None:
            lv.index = 0
            return
        lv.action_cursor_up()

    def action_choose(self) -> None:
        lv = self.query_one("#search_list", ListView)
        child = lv.highlighted_child
        if isinstance(child, SearchResultRow) and child.result.get("kind"):
            self.dismiss(child.result)

    @on(ListView.Selected, "#search_list")
    def _select_from_list(self, event: ListView.Selected) -> None:
        event.stop()
        if isinstance(event.item, SearchResultRow) and event.item.result.get("kind"):
            self.dismiss(event.item.result)


# ── Help (scrollable for short terminals) ────────────────────────────────────

class HelpModal(ModalScreen):
    DEFAULT_CSS = """
    HelpModal { align: center middle; }
    #help_box {
        width: 78;
        max-width: 95%;
        height: auto;
        max-height: 90%;
        border: solid $primary;
        background: $background;
        padding: 1 3;
        margin: 1 2;
    }
    #help_static {
        width: 100%;
        height: auto;
    }
    """

    def __init__(self, help_text: str = "") -> None:
        super().__init__()
        self._help_text = help_text

    def compose(self) -> ComposeResult:
        body = self._help_text or build_help_text()
        text = f"[bold $accent]MITs · help[/]\n\n{body}"
        with VerticalScroll(id="help_box"):
            yield Static(text, id="help_static", markup=True)

    def on_key(self, event: Key) -> None:
        vs = self.query_one("#help_box", VerticalScroll)
        if event.key in ("j", "down"):
            vs.scroll_down(animate=False)
            event.stop()
            return
        if event.key in ("k", "up"):
            vs.scroll_up(animate=False)
            event.stop()
            return
        if event.key == "pagedown":
            vs.scroll_page_down(animate=False)
            event.stop()
            return
        if event.key == "pageup":
            vs.scroll_page_up(animate=False)
            event.stop()
            return
        event.stop()
        self.dismiss()


# ── Notes ─────────────────────────────────────────────────────────────────────

class QuickTextArea(TextArea):
    # Override _on_key to intercept Enter before TextArea's native binding
    async def _on_key(self, event) -> None:
        if event.key == "enter":
            self.screen.action_save()
            event.stop()
        elif event.key in ("shift+enter", "alt+enter"):
            self.insert("\n")
            event.stop()
        else:
            await super()._on_key(event)


class NoteModal(ModalScreen):
    DEFAULT_CSS = """
    NoteModal { align: center middle; }
    #note_box {
        width: 64;
        max-width: 95%;
        height: auto;
        border: solid $primary;
        background: $background;
        padding: 1 2;
    }
    #note_title { height: 1; margin-bottom: 1; }
    QuickTextArea {
        height: 11;
        margin: 0;
        background: $boost;
        color: $foreground;
    }
    #note_hints { height: 1; color: $text-muted; margin-top: 1; }
    """
    BINDINGS = [
        Binding("ctrl+s", "save",   show=False),
        Binding("escape", "cancel", show=False),
    ]

    def __init__(self, task: dict) -> None:
        super().__init__()
        self.task_data = task

    def compose(self) -> ComposeResult:
        safe_title = escape(self.task_data.get("title", "")[:44])
        with Container(id="note_box"):
            yield Static(
                f"[bold $accent]notes:[/] [dim]{safe_title}[/]",
                id="note_title",
            )
            yield QuickTextArea(self.task_data.get("notes", ""), id="note_area")
            yield Static(
                "  [b $accent]Enter[/] save   •   [b $accent]Shift+Enter[/] newline   •   [b $accent]Esc[/] cancel",
                id="note_hints",
            )

    def on_mount(self) -> None:
        self.query_one("#note_area", QuickTextArea).focus()

    def action_save(self) -> None:
        self.dismiss(self.query_one("#note_area", QuickTextArea).text)

    def action_cancel(self) -> None:
        self.dismiss(None)


# ── Confirm ───────────────────────────────────────────────────────────────────

class ConfirmModal(ModalScreen):
    DEFAULT_CSS = """
    ConfirmModal { align: center middle; }
    #confirm_box {
        width: 64;
        max-width: 95%;
        height: auto;
        border: solid $primary;
        background: $background;
        padding: 1 2;
    }
    #confirm_msg   { height: auto; margin-bottom: 1; }
    #confirm_hints { height: 1; color: $text-muted; }
    """

    def __init__(self, message: str) -> None:
        super().__init__()
        self.message = message

    def compose(self) -> ComposeResult:
        with Container(id="confirm_box"):
            yield Static(f"[$error]⚠[/]  {self.message}", id="confirm_msg")
            yield Static(
                f"[$accent]{ESC}[y/enter][/][dim] confirm[/]   "
                f"[$accent]{ESC}[n/esc][/][dim] cancel[/]",
                id="confirm_hints",
            )

    def on_key(self, event: Key) -> None:
        event.stop()
        if event.key in ("y", "enter"):
            self.dismiss(True)
        elif event.key in ("n", "escape"):
            self.dismiss(False)


# ── Project Add ───────────────────────────────────────────────────────────────

class ProjectAddModal(ModalScreen):
    DEFAULT_CSS = _INPUT_CSS + """
    ProjectAddModal { align: center middle; }
    #proj_dialog {
        width: 48;
        max-width: 94%;
        height: auto;
        max-height: 90%;
        border: solid $primary;
        background: $background;
        padding: 1 2;
    }
    .fl         { height: 1; color: $text-muted; }
    #proj_err   { height: 1; color: $error; }
    #proj_hints { height: 1; color: $text-muted; margin-top: 1; }
    """

    def compose(self) -> ComposeResult:
        with Container(id="proj_dialog"):
            yield Static("[bold $accent]new project[/]")
            yield Static("[dim]name  >  (letters, numbers, - or _)[/]", classes="fl")
            yield Input(placeholder="e.g. work-api", id="inp_proj_name")
            yield Static("", id="proj_err")
            yield Static(
                f"[$accent]{ESC}[enter][/][dim] create[/]   "
                f"[$accent]{ESC}[esc][/][dim] cancel[/]",
                id="proj_hints",
            )

    def on_mount(self) -> None:
        self.query_one("#inp_proj_name", Input).focus()

    def on_key(self, event: Key) -> None:
        if event.key == "escape":
            event.stop()
            self.dismiss(None)

    @on(Input.Submitted, "#inp_proj_name")
    def _submit(self, event: Input.Submitted) -> None:
        raw = self.query_one("#inp_proj_name", Input).value.strip().lower()
        name = re.sub(r"\s+", "-", raw)
        if not name:
            self.dismiss(None)
            return
        if not _VALID_PROJECT_RE.match(name):
            self.query_one("#proj_err", Static).update(
                "use letters, numbers, '-' or '_'"
            )
            return
        self.dismiss(name)


# ── Weekly Review ─────────────────────────────────────────────────────────────

class ReviewScreen(ModalScreen):
    DEFAULT_CSS = """
    ReviewScreen { align: center middle; }
    #review_box {
        width: 66;
        max-width: 95%;
        height: auto;
        border: solid $primary;
        background: $background;
        padding: 1 2;
    }
    #review_header    { height: 1; margin-bottom: 1; }
    #review_task_box  { height: auto; padding: 0 0 1 0; }
    #review_task_name { height: 1; }
    #review_task_meta { height: 1; color: $text-muted; }
    #review_actions   { height: 1; margin-top: 1; }
    #review_progress  { height: 1; color: $text-muted; margin-top: 1; }
    #review_summary   { height: auto; }
    """
    BINDINGS = [
        Binding("k",      "keep",         show=False),
        Binding("t",      "move_today",   show=False),
        Binding("i",      "move_inbox",   show=False),
        Binding("s",      "move_someday", show=False),
        Binding("d",      "delete_task",  show=False),
        Binding("escape", "stop_review",  show=False),
    ]

    def __init__(self, tasks: list[dict]) -> None:
        super().__init__()
        self.review_tasks = [dict(t) for t in tasks]
        self.idx          = 0
        self.changes: list[tuple[str, str]] = []
        self.stats:   dict[str, int]        = {
            "kept": 0, "today": 0, "inbox": 0, "someday": 0, "delete": 0
        }
        self._done = False

    def compose(self) -> ComposeResult:
        with Container(id="review_box"):
            yield Static("", id="review_header")
            with Container(id="review_task_box"):
                yield Static("", id="review_task_name")
                yield Static("", id="review_task_meta")
            yield Static("", id="review_actions")
            yield Static("", id="review_progress")
            yield Static("", id="review_summary")

    def on_mount(self) -> None:
        self._update_display()

    def _update_display(self) -> None:
        total = len(self.review_tasks)
        E = ESC

        if self.idx >= total:
            self._show_summary()
            return

        task = self.review_tasks[self.idx]
        proj = f" [dim]#{escape(task['project'])}[/]" if task.get("project") else ""
        due  = f"  due:{escape(task['due'])}" if task.get("due") else ""
        rec  = f"  ↻{escape(task['recur'])}"  if task.get("recur") else ""

        self.query_one("#review_header", Static).update(
            f"[bold $accent]weekly review[/]  [dim]({self.idx + 1}/{total})[/]"
        )
        self.query_one("#review_task_name", Static).update(
            f"[bold]{escape(task.get('title', ''))}[/]{proj}"
        )
        self.query_one("#review_task_meta", Static).update(
            f"[dim]{escape(task.get('list', ''))}{due}{rec}[/]"
        )
        self.query_one("#review_actions", Static).update(
            f"[$accent]{E}[k][/][dim]eep[/]  "
            f"[$accent]{E}[t][/][dim]oday[/]  "
            f"[$accent]{E}[i][/][dim]nbox[/]  "
            f"[$accent]{E}[s][/][dim]omeday[/]  "
            f"[$accent]{E}[d][/][dim]elete[/]  "
            f"[$accent]{E}[esc][/][dim] stop[/]"
        )

        width  = 22
        filled = round(self.idx / total * width) if total else 0
        bar    = f"[$success]{'█' * filled}[/][dim]{'░' * (width - filled)}[/]"
        self.query_one("#review_progress", Static).update(bar)

    def _show_summary(self) -> None:
        self._done = True
        self.query_one("#review_header",   Static).update("[bold $accent]review complete[/]")
        self.query_one("#review_task_box", Container).display = False
        self.query_one("#review_actions",  Static).update("")
        self.query_one("#review_progress", Static).update("")
        s = self.stats
        self.query_one("#review_summary", Static).update(
            f"[dim]kept:{s['kept']}  today:{s['today']}  "
            f"inbox:{s['inbox']}  someday:{s['someday']}  "
            f"deleted:{s['delete']}[/]\n\n"
            f"[dim]press any key to close[/]"
        )

    def _step(self, action: str) -> None:
        if self._done or self.idx >= len(self.review_tasks):
            self.dismiss(self.changes)
            return
        task = self.review_tasks[self.idx]
        if action != "kept":
            self.changes.append((task["id"], action))
        self.stats[action] = self.stats.get(action, 0) + 1
        self.idx += 1
        self._update_display()

    def action_keep(self)         -> None: self._step("kept")
    def action_move_today(self)   -> None: self._step("today")
    def action_move_inbox(self)   -> None: self._step("inbox")
    def action_move_someday(self) -> None: self._step("someday")
    def action_delete_task(self)  -> None: self._step("delete")

    def action_stop_review(self) -> None:
        self.dismiss(self.changes)

    def on_key(self, event: Key) -> None:
        if self._done:
            event.stop()
            self.dismiss(self.changes)
