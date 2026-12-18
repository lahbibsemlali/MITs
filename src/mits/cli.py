#!/usr/bin/env python3
"""
MITs — terminal task manager enforcing the 3 Most Important Tasks method.

CLIG-compliant CLI. See https://clig.dev/
"""
from __future__ import annotations

import argparse
import json
import signal
import sys

from mits import __version__

# ── Ctrl+C — clean exit, no traceback ────────────────────────────────────────

def _handle_sigint(_sig, _frame) -> None:
    print(file=sys.stderr)
    sys.exit(0)


signal.signal(signal.SIGINT, _handle_sigint)


# ── Argument parser ───────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mits",
        description="Terminal task manager — 3 Most Important Tasks per day.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
examples:
  mits                          launch the TUI
  mits "fix the bug"            add to inbox
  mits today "fix the bug"      add to today
  mits today "fix +work"        add to today, tag project #work
  mits ls                       list all open tasks
  mits ls today                 list open tasks in today
  mits ls +work                 list open tasks in project #work
  mits done <id|query>          mark a matching task done
  mits mit <id|query>           toggle MIT ★ on a matching task
  mits --summary                print today's MITs and exit
  mits --summary --json         machine-readable summary (pipe to jq)
  mits --report                 print weekly markdown report
  mits --report > week.md       save report to file

inline task syntax (works in TUI add/edit prompts too):
  "today: title +project due:fri recur:daily ★"
  due values: today, tomorrow, mon-sun, +3 (days), 2026-04-10
  recur values: daily, weekly, weekdays
  list prefix: today: / inbox: / someday:  (at start or after title tokens)

environment variables:
  MITS_DATA        override data file path (legacy: MIT_DATA)
  MITS_MIT_LIMIT   override MIT limit (default: 3; legacy: MIT_MIT_LIMIT)
  NO_COLOR         disable color output (https://no-color.org/)

paths:
  data:   $XDG_DATA_HOME/mits/data.json     (~/.local/share/mits/data.json)
  config: $XDG_CONFIG_HOME/mits/config.json (~/.config/mits/config.json)

shell greeting — add to .zshrc / .bashrc:
  mits --summary

feedback & issues: https://github.com/lahbibsemlali/MITs/issues
""",
    )

    parser.add_argument(
        "list_or_title",
        nargs="?",
        metavar="CMD|LIST|TITLE",
        help="command (ls/done/mit), list (today/inbox/someday), or task title",
    )
    parser.add_argument(
        "rest",
        nargs="*",
        metavar="ARGS",
        help="task title, list/project filter, or search query",
    )
    parser.add_argument(
        "--summary",
        action="store_true",
        help="print today's MITs and stats, then exit (use in .zshrc)",
    )
    parser.add_argument(
        "--report",
        action="store_true",
        help="print weekly markdown report to stdout",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        dest="show_all",
        help="include completed tasks in `mits ls`",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="output --summary or `mits ls` in JSON format",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"mits {__version__}",
    )
    return parser


# ── Helpers ───────────────────────────────────────────────────────────────────

def _load_and_sync() -> dict:
    from mits.data import load_data, process_recurring, save_data, update_streak

    data = load_data()
    changed = process_recurring(data)
    if update_streak(data):
        changed = True
    if changed:
        save_data(data)
    return data


# ── CLI commands ──────────────────────────────────────────────────────────────

def cmd_summary(json_mode: bool = False) -> None:
    from mits.data import generate_summary, generate_summary_json

    data = _load_and_sync()
    if json_mode:
        print(generate_summary_json(data))
    else:
        from rich.console import Console

        from mits.logo import print_logo

        c = Console()
        print_logo(c)
        c.print(generate_summary(data))
    sys.exit(0)


def cmd_report() -> None:
    from mits.data import generate_report

    data = _load_and_sync()
    print(generate_report(data))
    sys.exit(0)


def cmd_ls(filters: list[str], show_all: bool = False, json_mode: bool = False) -> None:
    from rich.console import Console
    from rich.markup import escape

    from mits.data import VALID_LISTS, is_overdue

    data = _load_and_sync()
    tasks = list(data.get("tasks", []))

    list_filter: str | None = None
    proj_filter: str | None = None

    for tok in filters:
        low = tok.lower()
        if low in VALID_LISTS:
            list_filter = low
        elif tok.startswith("+") or tok.startswith("#"):
            proj_filter = tok[1:].lower()
        else:
            print(
                f"mits: unknown filter '{tok}'. Use today/inbox/someday or +project.",
                file=sys.stderr,
            )
            sys.exit(2)

    if not show_all:
        tasks = [t for t in tasks if not t.get("done")]
    if list_filter:
        tasks = [t for t in tasks if t.get("list") == list_filter]
    if proj_filter:
        tasks = [t for t in tasks if t.get("project", "").lower() == proj_filter]

    list_order = {"today": 0, "inbox": 1, "someday": 2}
    tasks.sort(
        key=lambda t: (
            bool(t.get("done")),
            not bool(t.get("is_mit")),
            list_order.get(t.get("list", ""), 3),
        )
    )

    if json_mode:
        print(json.dumps(tasks, indent=2))
        sys.exit(0)

    c = Console()
    if not tasks:
        scope = " ".join(filters) if filters else "all lists"
        c.print(f"[dim]no tasks ({escape(scope)})[/]")
        sys.exit(0)

    for t in tasks:
        tid = t.get("id", "")[:6]
        star = "[bold yellow]★[/] " if t.get("is_mit") and not t.get("done") else (
            "[dim]★[/] " if t.get("is_mit") else "  "
        )
        check = "[dim][✓][/]" if t.get("done") else "[ ]"
        title = escape(t.get("title", ""))
        if t.get("done"):
            title_fmt = f"[dim]{title}[/]"
        elif is_overdue(t):
            title_fmt = f"[bold red]{title}[/]"
        elif t.get("is_mit"):
            title_fmt = f"[bold]{title}[/]"
        else:
            title_fmt = title

        meta: list[str] = []
        if not list_filter:
            meta.append(f"[dim]{escape(t.get('list', ''))}[/]")
        if t.get("project"):
            meta.append(f"[cyan]#{escape(t['project'])}[/]")
        if t.get("due"):
            due_style = "red" if is_overdue(t) else "dim"
            meta.append(f"[{due_style}]due:{escape(t['due'])}[/]")
        if t.get("recur"):
            meta.append(f"[dim]↻{escape(t['recur'])}[/]")

        suffix = ("  " + "  ".join(meta)) if meta else ""
        c.print(f"[dim]{tid}[/] {star}{check} {title_fmt}{suffix}")

    sys.exit(0)


def _resolve_single_task(tasks: list[dict], query: str, verb: str) -> dict:
    from mits.data import find_tasks_by_query

    matches = find_tasks_by_query(tasks, query, include_done=False)
    if not matches:
        print(f"mits: no open task matching '{query}'", file=sys.stderr)
        sys.exit(1)

    if len(matches) == 1:
        return matches[0]

    # If the top match is an exact ID or exact title match, pick it.
    ql = query.strip().lower()
    if matches[0].get("id", "").lower() == ql or matches[0].get("title", "").lower() == ql:
        return matches[0]

    print(f"mits: multiple tasks match '{query}' — be more specific or use an ID:", file=sys.stderr)
    for t in matches[:8]:
        proj = f"  #{t['project']}" if t.get("project") else ""
        print(f"  {t['id']}  [{t['list']}] {t['title']}{proj}", file=sys.stderr)
    print(f"usage: mits {verb} <id>", file=sys.stderr)
    sys.exit(1)


def cmd_done(query_parts: list[str]) -> None:
    from mits.data import save_data, set_task_done, update_streak

    query = " ".join(query_parts).strip()
    if not query:
        print('mits: error: missing task id or query\nusage: mits done <id|query>', file=sys.stderr)
        sys.exit(2)

    data = _load_and_sync()
    task = _resolve_single_task(data.get("tasks", []), query, "done")
    set_task_done(task, True)
    update_streak(data)
    save_data(data)
    print(f"✓ done: {task['title']}")
    sys.exit(0)


def cmd_mit(query_parts: list[str]) -> None:
    from mits.data import active_mit_count, get_mit_limit, save_data

    query = " ".join(query_parts).strip()
    if not query:
        print('mits: error: missing task id or query\nusage: mits mit <id|query>', file=sys.stderr)
        sys.exit(2)

    data = _load_and_sync()
    task = _resolve_single_task(data.get("tasks", []), query, "mit")
    limit = get_mit_limit()

    if task.get("is_mit"):
        task["is_mit"] = False
        save_data(data)
        print(f"☆ MIT removed: {task['title']}")
        sys.exit(0)

    active = active_mit_count(data)
    if active >= limit:
        print(f"mits: limit of {limit} MITs reached — complete one first", file=sys.stderr)
        sys.exit(1)

    task["is_mit"] = True
    moved = ""
    if task.get("list") != "today":
        task["list"] = "today"
        moved = " (moved to today)"
    ob = data.setdefault("onboarding", {})
    ob["first_mit_set"] = True
    save_data(data)
    print(f"★ MIT ({active + 1}/{limit}): {task['title']}{moved}")
    sys.exit(0)


def cmd_add(list_or_title: str, rest: list[str]) -> None:
    from mits.data import (
        VALID_LISTS,
        active_mit_count,
        get_mit_limit,
        load_data,
        make_task,
        parse_quick_input,
        save_data,
        suggest_list,
    )

    low = list_or_title.lower()
    extra_title = " ".join(rest).strip() if rest else None

    if low in VALID_LISTS and extra_title:
        lst         = low
        final_title = extra_title

    elif low in VALID_LISTS and not extra_title:
        print(f"mits: error: list '{low}' given but no task title", file=sys.stderr)
        print(f'usage: mits {low} "task title"', file=sys.stderr)
        sys.exit(2)

    elif extra_title is not None:
        # First arg is not a valid list or subcommand — typo?
        suggestion = suggest_list(list_or_title)
        print(f"mits: '{list_or_title}' is not a valid list or command.", file=sys.stderr)
        if suggestion:
            print(f"did you mean '{suggestion}'?", file=sys.stderr)
            print(f'  mits {suggestion} "{extra_title}"', file=sys.stderr)
        else:
            print("valid lists: today, inbox, someday  (or commands: ls, done, mit)", file=sys.stderr)
        sys.exit(2)

    else:
        # Single arg — treat as task title, add to inbox
        lst         = "inbox"
        final_title = list_or_title

    result = parse_quick_input(final_title, default_list=lst)
    if not result["title"]:
        print("mits: error: task title cannot be empty", file=sys.stderr)
        sys.exit(2)

    data = load_data()

    project_name = result.get("project", "")
    if project_name:
        projects = data.setdefault("projects", [])
        if project_name not in projects:
            if sys.stdin.isatty():
                try:
                    ans = input(
                        f"mits: project '+{project_name}' is not in your list. Create it? [Y/n] "
                    ).strip().lower()
                except EOFError:
                    ans = "y"
                if ans in ("", "y", "yes"):
                    projects.append(project_name)
                else:
                    project_name = ""
                    result["project"] = ""
            else:
                print(
                    f"mits: creating new project '+{project_name}' (non-interactive)",
                    file=sys.stderr,
                )
                projects.append(project_name)

    # Enforce MIT limits (and auto-promote starred tasks to today if user didn't pick another list)
    limit = get_mit_limit()
    if result.get("is_mit"):
        if active_mit_count(data) >= limit:
            result["is_mit"] = False
            print(f"mits: limit of {limit} MITs reached — task added without ★", file=sys.stderr)

    task = make_task(
        result["title"],
        result["list"],
        project_name,
        result.get("due"),
        result.get("recur"),
    )
    task["is_mit"] = result.get("is_mit", False)

    data["tasks"].append(task)
    ob = data.setdefault("onboarding", {})
    ob["first_task_added"] = True
    if task["is_mit"]:
        ob["first_mit_set"] = True
    save_data(data)

    proj_tag = f"  +{project_name}" if project_name else ""
    star_tag = "  ★" if task["is_mit"] else ""
    print(f"⚡ added to {result['list']}: {result['title']}{proj_tag}{star_tag}")
    sys.exit(0)


# ── Entry point ───────────────────────────────────────────────────────────────

def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args   = parser.parse_args(argv)

    if args.summary:
        cmd_summary(json_mode=args.json)

    elif args.report:
        cmd_report()

    elif args.list_or_title:
        cmd = args.list_or_title.lower()
        if cmd == "ls":
            cmd_ls(args.rest, show_all=args.show_all, json_mode=args.json)
        elif cmd == "done":
            cmd_done(args.rest)
        elif cmd == "mit":
            cmd_mit(args.rest)
        else:
            cmd_add(args.list_or_title, args.rest)

    else:
        # Launch TUI only when stdin is an interactive terminal
        if not sys.stdin.isatty():
            parser.print_help(sys.stderr)
            sys.exit(1)
        from mits.app import ForgeApp

        ForgeApp().run()


if __name__ == "__main__":
    main()
