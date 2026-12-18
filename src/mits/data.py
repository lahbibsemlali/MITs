"""data.py — persistence, parsing, recurrence, streaks, and reporting for MITs.

Paths follow the XDG Base Directory spec:
  data:   $XDG_DATA_HOME/mits/data.json   (~/.local/share/mits/data.json)
  config: $XDG_CONFIG_HOME/mits/config.json (~/.config/mits/config.json)

Override via env:
  MITS_DATA=/path/to/data.json (legacy: MIT_DATA)
  MITS_MIT_LIMIT=3             (legacy: MIT_MIT_LIMIT)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

# ── Constants & paths (XDG + env override) ────────────────────────────────────

_LEGACY_DATA = Path.home() / ".forge" / "data.json"

VALID_LISTS = ("today", "inbox", "someday")
VALID_RECUR = ("daily", "weekly", "weekdays")
_RECUR_ALIASES = {
    "day": "daily",
    "daily": "daily",
    "every-day": "daily",
    "week": "weekly",
    "weekly": "weekly",
    "weekday": "weekdays",
    "weekdays": "weekdays",
    "workdays": "weekdays",
}


def _xdg_data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))


def _xdg_config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))


def get_data_path() -> Path:
    if "MITS_DATA" in os.environ:
        return Path(os.environ["MITS_DATA"])
    if "MIT_DATA" in os.environ:
        return Path(os.environ["MIT_DATA"])
    return _xdg_data_home() / "mits" / "data.json"


def get_config_path() -> Path:
    if "MITS_CONFIG" in os.environ:
        return Path(os.environ["MITS_CONFIG"])
    return _xdg_config_home() / "mits" / "config.json"


def get_mit_limit() -> int:
    raw = os.environ.get("MITS_MIT_LIMIT") or os.environ.get("MIT_MIT_LIMIT") or "3"
    try:
        val = int(raw)
        return val if val > 0 else 3
    except ValueError:
        return 3


DATA_PATH   = get_data_path()
CONFIG_PATH = get_config_path()
MIT_LIMIT   = get_mit_limit()


# ── Atomic JSON I/O ───────────────────────────────────────────────────────────

def _atomic_write_json(path: Path, payload: dict) -> None:
    """Write JSON atomically via temp file + os.replace to prevent corruption."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _backup_corrupt_file(path: Path) -> Path | None:
    """Move a corrupt JSON file aside so user data is never silently destroyed."""
    try:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = path.with_suffix(f".corrupt.{stamp}.json")
        shutil.copy2(path, backup)
        return backup
    except OSError:
        return None


# ── Migration from legacy paths ───────────────────────────────────────────────

def _maybe_migrate_mit_dir_to_mits(data_path: Path, config_path: Path) -> None:
    """Copy former ~/.local/share/mit/ and ~/.config/mit/ into mits/ if new paths are empty."""
    if "MITS_DATA" in os.environ or "MIT_DATA" in os.environ:
        return
    old_data = _xdg_data_home() / "mit" / "data.json"
    if old_data.exists() and not data_path.exists():
        data_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(old_data, data_path)
    old_cfg = _xdg_config_home() / "mit" / "config.json"
    if old_cfg.exists() and not config_path.exists():
        config_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(old_cfg, config_path)


def _maybe_migrate(data_path: Path) -> None:
    """Migrate ~/.forge/data.json → XDG path if legacy exists and XDG doesn't."""
    if "MITS_DATA" in os.environ or "MIT_DATA" in os.environ:
        return
    if _LEGACY_DATA.exists() and not data_path.exists():
        data_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(_LEGACY_DATA, data_path)


# ── Default schemas & storage ─────────────────────────────────────────────────

def _default_data() -> dict:
    return {
        "tasks":      [],
        "archive":    [],
        "projects":   [],
        "streaks":    {"last_date": "", "count": 0},
        "onboarding": {"first_task_added": False, "first_mit_set": False},
    }


def _normalize_task(task: dict) -> dict:
    task.setdefault("id", str(uuid.uuid4())[:8])
    task.setdefault("title", "")
    task.setdefault("list", "inbox")
    task.setdefault("project", "")
    task.setdefault("due", None)
    task.setdefault("recur", None)
    task.setdefault("notes", "")
    task.setdefault("is_mit", False)
    task.setdefault("done", False)
    task.setdefault("created", str(date.today()))
    task.setdefault("completed_at", None)
    return task


def load_data(path: Optional[Path] = None) -> dict:
    data_path = path or get_data_path()
    config_path = get_config_path()
    if path is None:
        _maybe_migrate_mit_dir_to_mits(data_path, config_path)
        _maybe_migrate(data_path)

    data_path.parent.mkdir(parents=True, exist_ok=True)
    if not data_path.exists():
        default = _default_data()
        _atomic_write_json(data_path, default)
        return default

    try:
        raw = json.loads(data_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("data root must be a JSON object")
        data = raw
    except (json.JSONDecodeError, OSError, ValueError):
        _backup_corrupt_file(data_path)
        default = _default_data()
        _atomic_write_json(data_path, default)
        return default

    # ── Forward-compatible schema migrations ──────────────────────────────────
    data.setdefault("tasks", [])
    data.setdefault("archive", [])
    data.setdefault("projects", [])
    data.setdefault("streaks", {"last_date": "", "count": 0})

    has_tasks = bool(data.get("tasks"))
    data.setdefault("onboarding", {
        "first_task_added": has_tasks,
        "first_mit_set":    any(t.get("is_mit") for t in data.get("tasks", [])),
    })

    for task in data["tasks"]:
        _normalize_task(task)
    for task in data["archive"]:
        _normalize_task(task)

    return data


def save_data(data: dict, path: Optional[Path] = None) -> None:
    data_path = path or get_data_path()
    _atomic_write_json(data_path, data)


def load_config(path: Optional[Path] = None) -> dict:
    config_path = path or get_config_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)
    default = {"theme": "dark", "hide_done": False}
    if not config_path.exists():
        _atomic_write_json(config_path, default)
        return default
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("config root must be a JSON object")
    except (json.JSONDecodeError, OSError, ValueError):
        _atomic_write_json(config_path, default)
        return default

    for k, v in default.items():
        raw.setdefault(k, v)
    return raw


def save_config(config: dict, path: Optional[Path] = None) -> None:
    config_path = path or get_config_path()
    _atomic_write_json(config_path, config)


# ── Task factory & helpers ────────────────────────────────────────────────────

def make_task(
    title:     str,
    list_name: str           = "inbox",
    project:   str           = "",
    due:       Optional[str] = None,
    recur:     Optional[str] = None,
    notes:     str           = "",
) -> dict:
    return {
        "id":           str(uuid.uuid4())[:8],
        "title":        title,
        "list":         list_name,
        "project":      project,
        "is_mit":       False,
        "done":         False,
        "created":      str(date.today()),
        "completed_at": None,
        "due":          due,
        "recur":        recur,
        "notes":        notes,
    }


def active_mit_count(data: dict) -> int:
    return sum(1 for t in data.get("tasks", []) if t.get("is_mit") and not t.get("done"))


def set_task_done(task: dict, done: bool, today: Optional[date] = None) -> None:
    """Toggle task completion while preserving is_mit for streak & weekly reporting."""
    today = today or date.today()
    task["done"] = done
    task["completed_at"] = str(today) if done else None


def archive_completed(
    data: dict,
    list_filter: Optional[str] = None,
    project_filter: Optional[str] = None,
) -> int:
    """Move completed non-recurring tasks into data['archive']. Returns count archived."""
    archive = data.setdefault("archive", [])
    kept: list[dict] = []
    archived_count = 0

    for task in data.get("tasks", []):
        matches_view = True
        if list_filter and task.get("list") != list_filter:
            matches_view = False
        if project_filter and task.get("project") != project_filter:
            matches_view = False

        # Keep done recurring tasks in place so process_recurring can respawn them tomorrow.
        if matches_view and task.get("done") and not task.get("recur"):
            archive.append(task)
            archived_count += 1
        else:
            kept.append(task)

    data["tasks"] = kept
    return archived_count


# ── Inline tag parsing ────────────────────────────────────────────────────────

_PROJECT_TOKEN_RE = re.compile(r"(?:^|\s)\+([A-Za-z0-9][A-Za-z0-9_-]*)")


def parse_inline_project(title: str) -> tuple[str, str]:
    """Extract +project from title. Returns (clean_title, project)."""
    match = _PROJECT_TOKEN_RE.search(title)
    if match:
        project = match.group(1).lower()
        clean = (title[:match.start()] + " " + title[match.end():]).strip()
        clean = " ".join(clean.split())
        return clean, project
    return title.strip(), ""


def normalize_recur(raw: str) -> Optional[str]:
    return _RECUR_ALIASES.get(raw.strip().lower())


def parse_quick_input(raw: str, default_list: str = "inbox") -> dict:
    """Parse a single-line task input with optional inline tokens:

      "fix SSR bug +work-api due:today recur:daily *"
      → title="fix SSR bug", project="work-api", due="<today>",
        recur="daily", is_mit=True, list="inbox"
    """
    is_mit  = False
    project = ""
    due     = None
    recur   = None
    lst     = default_list

    # list:xxx
    m = re.search(r"\b(today|inbox|someday):", raw, flags=re.IGNORECASE)
    if m:
        lst = m.group(1).lower()
        raw = (raw[:m.start()] + " " + raw[m.end():]).strip()

    # +project (supports hyphens & underscores, normalized to lowercase)
    m = _PROJECT_TOKEN_RE.search(raw)
    if m:
        project = m.group(1).lower()
        raw = (raw[:m.start()] + " " + raw[m.end():]).strip()

    # due:xxx (only consume valid date tokens or clear markers)
    m = re.search(r"\bdue:(\S+)", raw, flags=re.IGNORECASE)
    if m:
        token = m.group(1)
        parsed = parse_due(token)
        if parsed is not None or token.strip().lower() in ("none", "-", "n"):
            due = parsed
            raw = (raw[:m.start()] + " " + raw[m.end():]).strip()

    # recur:xxx (only consume valid recurrence values)
    m = re.search(r"\brecur:(\S+)", raw, flags=re.IGNORECASE)
    if m:
        norm = normalize_recur(m.group(1))
        if norm is not None or m.group(1).strip().lower() in ("none", "-"):
            recur = norm
            raw = (raw[:m.start()] + " " + raw[m.end():]).strip()

    # MIT marker: ★ anywhere, or standalone trailing *
    raw = " ".join(raw.split())
    if "★" in raw:
        is_mit = True
        raw = raw.replace("★", " ").strip()
        raw = " ".join(raw.split())
    if re.search(r"(?:^|\s)\*\s*$", raw):
        is_mit = True
        raw = re.sub(r"(?:^|\s)\*\s*$", "", raw).strip()
        raw = " ".join(raw.split())

    title = " ".join(raw.split())
    return {
        "title":   title,
        "project": project,
        "due":     due,
        "recur":   recur,
        "is_mit":  is_mit,
        "list":    lst,
    }


# ── Typo suggestions & fuzzy search ───────────────────────────────────────────

def suggest_list(given: str) -> Optional[str]:
    from difflib import get_close_matches

    matches = get_close_matches(given.lower(), VALID_LISTS, n=1, cutoff=0.5)
    return matches[0] if matches else None


def fuzzy_match(query: str, text: str) -> tuple[bool, int]:
    """Return (matched, score) for query against text.

    Scores: exact > prefix > word-boundary > substring > ordered fuzzy subsequence.
    """
    q = query.strip().lower()
    if not q:
        return True, 1
    t = text.lower()
    if not t:
        return False, 0

    if t == q:
        return True, 120
    if t.startswith(q):
        return True, 90

    # Word boundary match (e.g. "bug" in "fix SSR bug")
    idx = t.find(q)
    if idx != -1:
        at_boundary = idx == 0 or not t[idx - 1].isalnum()
        return True, (75 if at_boundary else 55)

    # Multi-word queries: all space-separated tokens present in text
    tokens = q.split()
    if len(tokens) > 1:
        if all(tok in t for tok in tokens):
            return True, 50

    # Ordered fuzzy subsequence match
    qi = 0
    consecutive = 0
    best_streak = 0
    boundary_hits = 0
    for ti, ch in enumerate(t):
        if qi < len(q) and ch == q[qi]:
            if ti == 0 or not t[ti - 1].isalnum():
                boundary_hits += 1
            qi += 1
            consecutive += 1
            if consecutive > best_streak:
                best_streak = consecutive
        else:
            consecutive = 0

    if qi == len(q):
        density = int(len(q) / max(len(t), 1) * 15)
        return True, 15 + best_streak * 4 + boundary_hits * 3 + density

    return False, 0


def find_tasks_by_query(
    tasks: list[dict],
    query: str,
    include_done: bool = False,
) -> list[dict]:
    """Find matching tasks by exact ID, ID prefix, or fuzzy title/project match."""
    q = query.strip().lower()
    pool = tasks if include_done else [t for t in tasks if not t.get("done")]
    if not q:
        return []

    # Exact ID or unique ID prefix wins immediately
    exact_id = [t for t in pool if t.get("id", "").lower() == q]
    if exact_id:
        return exact_id
    prefix_id = [t for t in pool if t.get("id", "").lower().startswith(q)]
    if prefix_id:
        return prefix_id

    scored: list[tuple[int, dict]] = []
    for t in pool:
        hay = f"{t.get('title', '')} #{t.get('project', '')}"
        matched, score = fuzzy_match(q, t.get("title", ""))
        if not matched:
            matched, score = fuzzy_match(q, hay)
            score = max(1, score - 10) if matched else 0
        if matched:
            scored.append((score, t))

    scored.sort(key=lambda pair: (-pair[0], pair[1].get("title", "").lower()))
    return [t for _, t in scored]


# ── Due date helpers ──────────────────────────────────────────────────────────

def parse_due(raw: str, today: Optional[date] = None) -> Optional[str]:
    raw   = raw.strip().lower()
    today = today or date.today()

    if raw in ("", "none", "-", "n"):
        return None
    if raw == "today":
        return str(today)
    if raw in ("tomorrow", "tmr", "tom"):
        return str(today + timedelta(days=1))
    if raw in ("nextweek", "next-week"):
        return str(today + timedelta(days=7))

    day_map = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
    if len(raw) >= 3 and raw[:3] in day_map:
        full_names = {
            "mon": "monday", "tue": "tuesday", "wed": "wednesday",
            "thu": "thursday", "fri": "friday", "sat": "saturday", "sun": "sunday",
        }
        prefix = raw[:3]
        if raw == prefix or raw == full_names[prefix]:
            delta = (day_map[prefix] - today.weekday()) % 7 or 7
            return str(today + timedelta(days=delta))

    # +N days
    m = re.match(r"^\+(\d+)$", raw)
    if m:
        return str(today + timedelta(days=int(m.group(1))))

    # ISO date
    try:
        date.fromisoformat(raw)
        return raw
    except ValueError:
        return None


def is_overdue(task: dict, today: Optional[date] = None) -> bool:
    if not task.get("due") or task.get("done"):
        return False
    today = today or date.today()
    try:
        return date.fromisoformat(task["due"]) < today
    except ValueError:
        return False


def due_label(task: dict, today: Optional[date] = None) -> str:
    """Return a Rich-markup due-date label, or empty string."""
    due = task.get("due")
    if not due:
        return ""
    today = today or date.today()
    try:
        d     = date.fromisoformat(due)
        delta = (d - today).days
        if delta < 0:
            return f"[bold $error](overdue {abs(delta)}d)[/]"
        if delta == 0:
            return "[bold $warning](due today)[/]"
        if delta == 1:
            return "[dim](tomorrow)[/]"
        return f"[dim](in {delta}d)[/]"
    except ValueError:
        return ""


# ── Recurring task logic ──────────────────────────────────────────────────────

def _next_recurring_due(old_due: Optional[str], recur: str, today: date) -> Optional[str]:
    """Advance stale due dates on respawned recurring tasks so they aren't born overdue."""
    if not old_due:
        return None
    try:
        parsed = date.fromisoformat(old_due)
    except ValueError:
        return None
    if parsed >= today:
        return old_due
    if recur == "weekly":
        return str(today + timedelta(days=7))
    return str(today)


def process_recurring(data: dict, today: Optional[date] = None) -> bool:
    """Respawn done recurring tasks. Returns True if data changed."""
    today      = today or date.today()
    today_str  = str(today)
    new_tasks: list[dict] = []
    remove_ids: set[str]  = set()

    for task in data.get("tasks", []):
        if not (task.get("done") and task.get("recur")):
            continue

        ref_str = task.get("completed_at") or task.get("created") or today_str
        if ref_str >= today_str:
            continue  # completed today, not yet time to respawn

        recur        = task["recur"]
        weekday      = today.weekday()
        should_spawn = False

        if recur == "daily":
            should_spawn = True
        elif recur == "weekly":
            try:
                ref_date = date.fromisoformat(ref_str)
                days_since = (today - ref_date).days
                should_spawn = days_since >= 7 or weekday == ref_date.weekday()
            except ValueError:
                should_spawn = True
        elif recur == "weekdays":
            should_spawn = weekday < 5

        if should_spawn:
            new_task = make_task(
                task["title"],
                task["list"],
                task.get("project", ""),
                _next_recurring_due(task.get("due"), recur, today),
                recur,
                notes=task.get("notes", ""),
            )
            new_task["created"] = today_str
            new_tasks.append(new_task)
            remove_ids.add(task["id"])

    if remove_ids:
        # Preserve completed instances in archive for weekly reporting
        archive = data.setdefault("archive", [])
        for t in data["tasks"]:
            if t["id"] in remove_ids:
                archive.append(t)
        data["tasks"] = [t for t in data["tasks"] if t["id"] not in remove_ids]
        data["tasks"].extend(new_tasks)
        return True
    return False


# ── Streak tracking ───────────────────────────────────────────────────────────

def update_streak(data: dict, today: Optional[date] = None) -> bool:
    """Update the daily MIT-completion streak counter. Returns True if streaks changed.

    A streak day is earned when at least one MIT was completed on that day and no
    MITs remain incomplete for that day. Call on launch and whenever a task is
    marked done.
    """
    today         = today or date.today()
    today_str     = str(today)
    yesterday_str = str(today - timedelta(days=1))
    two_days_str  = str(today - timedelta(days=2))

    streaks = data.setdefault("streaks", {"last_date": "", "count": 0})
    before  = dict(streaks)
    last    = streaks.get("last_date", "")
    count   = int(streaks.get("count", 0))

    all_tasks = data.get("tasks", []) + data.get("archive", [])

    # Check if yesterday earned a streak day (e.g. completed before midnight)
    if last not in (yesterday_str, today_str):
        y_done_mits = [
            t for t in all_tasks
            if t.get("is_mit") and t.get("done")
            and (t.get("completed_at") == yesterday_str
                 or (not t.get("completed_at") and t.get("created") == yesterday_str))
        ]
        y_open_mits = [
            t for t in data.get("tasks", [])
            if t.get("is_mit") and not t.get("done") and t.get("created") == yesterday_str
        ]
        if y_done_mits and not y_open_mits:
            count = (count + 1) if last == two_days_str else 1
            last = yesterday_str
        elif last and last < yesterday_str:
            count = 0

    # Check if today has earned a streak day (at least 1 MIT completed today, 0 open MITs)
    if last != today_str:
        t_done_mits = [
            t for t in all_tasks
            if t.get("is_mit") and t.get("done") and t.get("completed_at") == today_str
        ]
        t_open_mits = [
            t for t in data.get("tasks", [])
            if t.get("is_mit") and not t.get("done")
        ]
        if t_done_mits and not t_open_mits:
            count = (count + 1) if last == yesterday_str else 1
            last = today_str

    streaks["count"] = count
    streaks["last_date"] = last
    return streaks != before


# ── Report generator ──────────────────────────────────────────────────────────

def generate_report(data: dict, today: Optional[date] = None) -> str:
    today          = today or date.today()
    week_start     = today - timedelta(days=today.weekday())
    week_start_str = str(week_start)
    streak         = data.get("streaks", {}).get("count", 0)

    all_tasks = data.get("tasks", []) + data.get("archive", [])
    completed_week = [
        t for t in all_tasks
        if t.get("done") and (
            (t.get("completed_at") and t["completed_at"] >= week_start_str)
            or (not t.get("completed_at") and t.get("created", "") >= week_start_str)
        )
    ]
    incomplete = [t for t in data.get("tasks", []) if not t.get("done")]
    mits_done_week = sum(1 for t in completed_week if t.get("is_mit"))

    lines = [f"# Week of {week_start} — MITs report\n"]

    lines.append(f"## ✓ Completed this week ({len(completed_week)})\n")
    for t in completed_week:
        star = "★ " if t.get("is_mit") else ""
        proj = f"  #{t['project']}" if t.get("project") else ""
        lines.append(f"- [x] {star}{t['title']}{proj}")
    if not completed_week:
        lines.append("_None_")

    lines.append(f"\n## ✗ Incomplete ({len(incomplete)})\n")
    for t in incomplete:
        star = "★ " if t.get("is_mit") else ""
        proj = f"  #{t['project']}" if t.get("project") else ""
        due  = f"  due:{t['due']}" if t.get("due") else ""
        lines.append(f"- [ ] {star}{t['title']}{proj}{due}")
    if not incomplete:
        lines.append("_None_")

    lines.append("\n## Stats\n")
    lines.append(f"- Tasks completed this week: {len(completed_week)}")
    if mits_done_week > 0:
        lines.append(f"- MITs completed this week: ★ {mits_done_week}")
    if streak > 0:
        lines.append(f"- Streak: 🔥 {streak}d")

    return "\n".join(lines) + "\n"


# ── Shell summary ─────────────────────────────────────────────────────────────

def generate_summary(data: dict, today: Optional[date] = None) -> str:
    """Plain-text summary for shell greeting — no Rich markup."""
    today       = today or date.today()
    weekday     = today.strftime("%A, %B %d")
    tasks       = data.get("tasks", [])
    limit       = get_mit_limit()
    mits        = [t for t in tasks if t.get("is_mit") and not t.get("done")]
    today_count = sum(1 for t in tasks if t["list"] == "today" and not t.get("done"))
    inbox_count = sum(1 for t in tasks if t["list"] == "inbox" and not t.get("done"))
    overdue_cnt = sum(1 for t in tasks if is_overdue(t, today=today))
    streak      = data.get("streaks", {}).get("count", 0)

    lines = [f"⚡ MITs — {weekday}", ""]

    if mits:
        lines.append(f"  MITs ({len(mits)}/{limit})")
        for t in mits:
            proj = f"  #{t['project']}" if t.get("project") else ""
            lines.append(f"  ★ {t['title']:<40}{proj}")
    else:
        lines.append(f"  MITs (0/{limit})  — none set")

    lines.append("")
    parts = [f"today: {today_count}", f"inbox: {inbox_count}"]
    if overdue_cnt > 0:
        parts.append(f"overdue: !{overdue_cnt}")
    if streak > 0:
        parts.append(f"streak: 🔥{streak}d")
    lines.append("  " + "   ".join(parts))
    lines.append("")

    return "\n".join(lines)


def generate_summary_json(data: dict, today: Optional[date] = None) -> str:
    """JSON summary for machine consumption."""
    today       = today or date.today()
    tasks       = data.get("tasks", [])
    limit       = get_mit_limit()
    mits        = [t for t in tasks if t.get("is_mit") and not t.get("done")]
    today_tasks = [t for t in tasks if t["list"] == "today" and not t.get("done")]
    overdue_cnt = sum(1 for t in tasks if is_overdue(t, today=today))
    streak      = data.get("streaks", {}).get("count", 0)

    output = {
        "date":          str(today),
        "mits":          [
            {"id": t["id"], "title": t["title"], "project": t.get("project", "")}
            for t in mits
        ],
        "mit_count":     len(mits),
        "mit_limit":     limit,
        "today_count":   len(today_tasks),
        "inbox_count":   sum(1 for t in tasks if t["list"] == "inbox" and not t.get("done")),
        "overdue_count": overdue_cnt,
        "total_tasks":   len(tasks),
        "streak":        streak,
    }
    return json.dumps(output, indent=2)
