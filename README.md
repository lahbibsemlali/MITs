# MITs ⚡

[![PyPI version](https://img.shields.io/pypi/v/mits-cli.svg)](https://pypi.org/project/mits-cli/)
[![Python 3.10+](https://img.shields.io/pypi/pyversions/mits-cli.svg)](https://pypi.org/project/mits-cli/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> A terminal task manager built around the **3 Most Important Tasks** method — focus on what actually matters today.

<p align="center">
  <img src="assets/demos/demo-main.gif" alt="MITs main UI" width="720">
</p>

<p align="center">
  <img src="assets/demos/demo-search.gif" alt="MITs global search" width="720">
</p>

---

## Install

**Recommended — installs globally and keeps it isolated:**

```bash
pipx install mits-cli
mits
```

**With pip (inside a virtualenv):**

```bash
pip install mits-cli
mits
```

**From source:**

```bash
git clone https://github.com/lahbibsemlali/MITs.git
cd MITs
make install
make launch
```

---

## What it does

Each day you pick **up to 3 Most Important Tasks** (★). Everything else lives in your inbox or someday list. At the end of the day you know exactly what you shipped.

| | |
|---|---|
| **★ MIT limit** | Max 3 active starred tasks per day — forces real prioritisation |
| **Due dates** | `due:today`, `due:tomorrow`, weekday names, `+3` (days from now), ISO dates |
| **Recurring** | `recur:daily`, `weekly`, `weekdays` — auto-reschedules on completion |
| **Projects** | `+tag` syntax (supports hyphens), project overview, and interactive drill-down |
| **Global search** | Fuzzy search across tasks, notes, and projects (`/` or `ff`) |
| **Undo & Archive** | Full undo stack (`u`), hide completed (`x`), archive done (`c`) |
| **Weekly review** | `W` — triage everything outstanding across all lists |
| **Themes** | `t` to cycle through palettes, persisted in config |
| **CLI workflow** | Capture, list (`ls`), complete (`done`), and star (`mit`) without opening the TUI |
| **Shell greeting** | One-liner summary for your `.zshrc` / `.bashrc` |

---

## CLI workflow

Manage tasks directly from the shell — no need to open the TUI:

```bash
# Quick capture
mits "fix the rlinks bug"              # → inbox
mits "fix SSR bug +work-api"           # → inbox, tagged #work-api
mits today "read x86 calling conv"     # → today
mits someday "learn heap exploit"      # → someday
mits "deploy hotfix +work due:today *" # → inbox, MIT-starred

# List, complete, and star
mits ls                                # list all open tasks
mits ls today                          # list open tasks in today
mits ls +work --all                    # list all tasks in #work (including done)
mits ls --json                         # machine-readable JSON task list
mits done "SSR bug"                    # mark matching task done (ID or fuzzy query)
mits mit "calling conv"                # toggle MIT ★ on matching task
```

**Inline syntax** (also works in the TUI add/edit prompt with live preview):

```
title  +project  due:fri  recur:daily  ★ (or *)
```

| Token | Example | Effect |
|---|---|---|
| `+project` | `+work`, `+mits-cli` | Tag with a project |
| `due:` | `due:today`, `due:tmr`, `due:mon`, `due:+3`, `due:2026-05-01` | Set due date |
| `recur:` | `recur:daily`, `recur:weekly`, `recur:weekdays` | Recurring task |
| `★` or trailing `*` | `fix bug *` | Mark as MIT |
| `today:` / `inbox:` / `someday:` | `today: plan sprint` | Set target list |

---

## Shell greeting

Print today's MITs and stats every time you open a terminal. Add to `~/.zshrc` or `~/.bashrc`:

```bash
mits --summary
```

Example output:

```
╔╗╔╗ ╦ ╔╦╗ ╔═╗
║╚╝║ ║  ║  ╚═╗
╩  ╩ ╩  ╩  ╚═╝

⚡ MITs — Monday, April 07

  MITs (2/3)
  ★ fix rlinks_client SSR bug     #work
  ★ solve Rainfall level3         #rainfall

  today: 4   inbox: 7   streak: 🔥4d
```

Machine-readable version for scripts:

```bash
mits --summary --json | jq .mit_count
```

---

## Keybindings

| Key | Action |
|---|---|
| `a` | Add task (live syntax preview) |
| `e` | Edit task |
| `n` | Notes |
| `m` | Toggle MIT ★ |
| `Space` | Toggle done |
| `J` / `K` | Reorder task down / up |
| `x` | Show / hide completed tasks |
| `c` | Archive completed tasks |
| `u` | Undo |
| `D` | Delete task (`D` again to confirm) |
| `M` / `i` / `s` | Move task → Today / Inbox / Someday |
| `Enter` / `o` | Open view or drill into selected project |
| `/` or `ff` | Global fuzzy search (tasks, notes & projects) |
| `Tab` / `Ctrl+j` / `Ctrl+k` | Switch sidebar ↔ list |
| `h` / `Esc` | Back to sidebar (or back from project drill-down) |
| `v` | Toggle detail panel |
| `W` | Weekly review |
| `t` | Cycle theme |
| `?` | Full help |
| `q` | Quit |

---

## Data & config

| | Path |
|---|---|
| Tasks | `~/.local/share/mits/data.json` |
| Config | `~/.config/mits/config.json` |

Override with `MITS_DATA=/path/to/data.json` and `MITS_MIT_LIMIT=3`.

---

## Development

```bash
make install    # create venv + editable install with dev tools
make launch     # run TUI
make dev        # run with Textual devtools
make test       # run pytest suite
make lint       # run ruff linter
make build      # build sdist + wheel → dist/
make report     # print weekly markdown report
make reset      # wipe local data (careful)
make clean      # remove .venv and caches
```

**Publishing:**

```bash
# 1. bump version in pyproject.toml and src/mits/__init__.py
make build
python -m twine upload dist/*
```

---

## Repository layout

```
MITs/
├── src/mits/
│   ├── __init__.py     # package metadata
│   ├── __main__.py     # python -m mits entry
│   ├── cli.py          # CLI entry point (capture, ls, done, mit, summary, report)
│   ├── app.py          # TUI application
│   ├── data.py         # atomic persistence, parsing, recurrence, streaks, fuzzy search
│   ├── logo.py         # ASCII art logo
│   ├── help_text.py    # in-app help content
│   ├── themes.py       # colour palettes
│   └── widgets/        # sidebar, task panel, project panel, detail panel, modals
├── tests/              # unit, CLI, and Textual Pilot TUI tests
├── assets/demos/       # README GIFs
├── pyproject.toml
├── Makefile
└── LICENSE
```

---

## License

[MIT](LICENSE)
